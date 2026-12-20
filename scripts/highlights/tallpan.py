"""Where the window of the tall (9:16) reel stands in the wide 4K film, frame by frame, for one point, from the players and the hits.

No ball detector and no pose. The plan uses what is measured: where the four players are (player_tracks.py) and who
hits when (a hits file, for example of hits.py). It trusts the `sure` / `unsure` of the hits file and nothing else.
A pure planner: numbers in, numbers out, no pictures. The previews are cut by tallpan_render.py.

One plan = one point (an entry of reel/points-v1.json: clip, tracks, film_offset_s, serve_t, dead_t, server). Clip
time = film time - film_offset_s. The plan covers the clip frames from LEAD before the serve to TAIL after dead_t
(clamped to the clip) and nothing else; `frame0` is its first clip frame.

How it works
1. Targets. A `sure` hit gives a target: the hitter's box (the union of the boxes from PRE before to POST after the
   hit) must be inside the window. An `unsure` hit gives a target only when its `alt` is the other player of the
   same pair (the pair from the tracks file), both partners have a known place on every track frame from PRE before to
   POST after the hit, and one window holds the two of them (then the target is the two of them: the hitter is one of
   the two, so this is no guess). Else it gives no target, and while the ball flies to such a hit (from the hit before
   it, at most FLIGHT_MAX, to STILL_S after it) no move is in progress (rule 4). A player whose place is `unsure`, `gap`
   or `out` at the hit gives no target. Every hit without a target is listed with the reason.
2. The serve. The server's box from the first frame of the plan to SERVE_POST after the serve of the entry must be
   inside the window; the window does not move before then. `serve.held` says what the finished path does, frame by
   frame: `full` only when the server's place is known at the serve and on every frame of that span; else `not
   measured` with the count of known frames, or `middle 60%` / `no` with the share of frames.
3. The path. A dynamic programme over (target, window place, direction of the last move) chooses where the window
   stands at each target and which targets it lets go. The places it tries are a GRID plus the exact edges of every
   target's interval, so a narrow interval is never lost between two grid points. Between two targets the window
   makes one move or stays. A move is a minimum-jerk curve (speed and acceleration start and end at zero: no jolt);
   its time is the longest of (the time the limits need, T_EASY) that fits between the end of one hit and the start of
   the next target. A move may pass over targets between, but only if (a) it makes none of them worse than a stay and
   (b) at no time of the move does it go away from the next target (the hitter's box at the hit) while that target
   is outside the window (tested exactly at the window's place along the move, for every target it passes, from the
   frame at or before the start of the move: the path moves from the next frame, and the measure sees that step at
   the frame before it). Cost = misses (C_MISS, or C_PART for the middle 60%) + LAMBDA per
   window width moved + C_MOVE per move + C_TURN per change of direction. The limits are hard: a move that breaks
   one is not made, so the window goes only as far as the limits allow or stays, whichever costs less.
4. The measure (`measure`, against truth hits): a hit is held when the hitter's box is inside the window on every
   frame from PRE before to POST after the hit (the serve: from the first frame of the plan to SERVE_POST after it).
   A frame where the hitter's place is not known is not measured, and a hit with such a frame is not held; the table
   counts these hits apart ("span not fully measured").
5. Every frame (29.97 a second) gets the left edge `x` of the window (`--width`: 1840 for layout B, 1778 for layout
   C); `moves` says for each move which hits of which players it holds. `check_limits` measures the finished path
   against the limits again, every turn included.

Constants and why they have their value (px = 4K pixels; W/s = window widths a second, W = 1840 px)
  LEAD 2.0 s, TAIL 2.5 s  the span of a point: the brief (2.0 s before the serve, 2.5 s after the end of play).
  PRE 0.3 s, POST 0.2 s  the hitter must be in the window from the back swing to the end of the stroke (a stroke on
                         the pose files lasts 0.3-0.6 s round the contact). The measure uses the same span.
  SERVE_POST 0.5 s       the server stays in the window until the follow-through of the serve is over.
  MARGIN 30 px           the plan keeps the box this far inside the edge where it can (track boxes move 10-30 px
                         from one track frame to the next); else 0; the measure uses no margin.
  GRID 10 px             the places the programme tries besides the exact interval edges (0.5% of W).
  STILL_S 0.15 s, FLIGHT_MAX 4.0 s   no move while the ball flies to an unsure hit that gives no target: from the
                         hit before it (at most 4.0 s before: GAP_MAX of hits.py, the longest gap the hits file allows
                         between two hits; a lob off the back glass lasts up to 3.35 s in the dev truth) to 0.15 s after
                         it (rule 4: a move then goes toward one of the two on a guess; 0.15 s is the match tolerance of
                         the hits measure).
  C_MISS 1, C_PART 0.5   a target not held costs 1; a target of which only the middle 60% is held costs 0.5.
  Presets (one code; the limits are hard, the costs choose among the moves that the limits allow):
              VMAX           AMAX              DEAD    TURN_GAP  T_EASY  LAMBDA  C_MOVE  C_TURN
    calm      450 px/s       450 px/s^2        150 px  4.0 s     3.0 s   0.40    0.25    0.60
              0.24 W/s       0.24 W/s^2        0.08 W
    follow    1500 px/s      2500 px/s^2       60 px   1.5 s     1.5 s   0.10    0.05    0.10
              0.82 W/s       1.36 W/s^2        0.03 W
  VMAX: the peak speed. Calm: the background crosses the tall picture in 4.1 s at the peak (7.7 s on average over a
    move), a slow pan of a film camera; a move from one side to the other (1000 px) takes 4.2 s, so calm cannot
    follow near partners who hit in turn. Follow: a move of 1000 px fits in 1.5 s, the time from one hit to the next.
  AMAX: the peak acceleration of a move; with the minimum-jerk curve the speed rises and falls with no step.
  DEAD: no move shorter than this (calm: 8% of the window, a move under it reads as a wobble).
  TURN_GAP: a move against the direction of the move before starts this long after the start of that move or
    later, so two changes of direction are at least TURN_GAP apart (calm: no back-and-forth faster than 4 s).
  T_EASY: a move takes at least this time when the time between the hits allows it (a move slower than the limits).
  LAMBDA, C_MOVE, C_TURN: the price of a window width of motion, of a move, of a change of direction, in misses.
  VMAX and AMAX may be infinite (no limit); the other numbers must be finite and not negative.

Known limits (measured on the first film, phone on the near back glass, 20 December 2026)
- The two near players stand about 2500 px apart in the 4K frame and are often partly outside it, so no window of
  1840 px holds the near hitters and stays calm. On the two held-out points (34 truth hits, hold over the whole
  stroke): `calm` holds 20 (near 7 of 16, far 13 of 16) with no turn and no wrong-way move; `follow` holds 23 (near 8)
  with 1 turn. On the five dev points `calm` holds as many hits as a window that never moves (22 of 46 each).
  The pan adds little from this camera place; layout C (the wide strip above the window) shows the hitters it misses.
- The planner is only as good as the hits file: it moves on `sure` hits only, and about 4 of 10 hits are sure.
- A serve span with a frame where the server's place is not known is written as "not measured", never as held. The
  tracks have no place in the fade at the start of a clip, so cut the clips without a fade before the tracks are made.

Commands (python is ~/kicksmash/venv/bin/python; F is ~/kicksmash/handoff/film-reports/IMG_7826)
  plan:      tallpan.py plan --points F/reel/points-v1.json --point 02 --hits HITS.json --preset calm [--width 1778]
                 --out plan-calm-w1840-point-02.json
  baseline:  tallpan.py baseline centre|oracle --points F/reel/points-v1.json --point 02 [--truth TRUTH] [--width W] --out PLAN.json
  measure:   tallpan.py measure PLAN TRACKS TRUTH [PLAN TRACKS TRUTH ...] --out PREFIX           (PREFIX.md, .json)
  trade:     tallpan.py trade --dir F --points 00a,00b,02,04a,04b --hits-dir DIR --out PREFIX   (hold against VMAX)
  plot:      tallpan.py plot PLAN [PLAN ...] --tracks TRACKS --truth TRUTH --out PNG

Known limits: a near player who is `out` (beside the picture) or `unsure` at the hit gives no target, so the window
never goes to him; a hit that the hits file misses or calls unsure gives no target; the hits file's time can be
0.2-0.6 s off, and the hold span (PRE, POST) covers only part of that.
"""
import os, json, math, argparse

import numpy as np

FPS = 30000 / 1001
W4, H4 = 3840, 2160
W_B, W_C = 1840, 1778
LEAD, TAIL = 2.0, 2.5
PRE, POST = 0.3, 0.2
SERVE_POST = 0.5
MARGIN = 30.0
GRID = 10.0
STILL_S, FLIGHT_MAX = 0.15, 4.0
C_MISS, C_PART = 1.0, 0.5
MJ_V, MJ_A = 1.875, 5.7735   # minimum-jerk curve: peak speed = 1.875 d/T, peak acceleration = 5.7735 d/T^2
TOL = 0.5                    # px: the measure's tolerance on a box edge
PLAYERS = ('1', '2', '3', '4')
KNOWN = ('seen', 'partly')   # a box in these states is a measured place; unsure, gap and out are not
X_DEC = 3                    # decimals of x in the plan file

PRESETS = {
    'calm': dict(VMAX=450.0, AMAX=450.0, DEAD=150.0, TURN_GAP=4.0, T_EASY=3.0, LAMBDA=0.40, C_MOVE=0.25, C_TURN=0.60),
    'follow': dict(VMAX=1500.0, AMAX=2500.0, DEAD=60.0, TURN_GAP=1.5, T_EASY=1.5, LAMBDA=0.10, C_MOVE=0.05, C_TURN=0.10),
}


def finite(*v):
    return all(isinstance(a, (int, float)) and not isinstance(a, bool) and math.isfinite(a) for a in v)


def check_params(P, w):
    for k in ('VMAX', 'AMAX'):
        v = P[k]
        if not isinstance(v, (int, float)) or math.isnan(v) or v < 0: raise ValueError(f'{k} must be a number >= 0 (inf = no limit), not {v!r}')
    for k in ('DEAD', 'TURN_GAP', 'T_EASY', 'LAMBDA', 'C_MOVE', 'C_TURN'):
        if not finite(P[k]) or P[k] < 0: raise ValueError(f'{k} must be a finite number >= 0, not {P[k]!r}')
    if not finite(w) or not (1 <= w <= W4): raise ValueError(f'width must be 1..{W4}, not {w!r}')


# ---------- the inputs ----------

class Tracks:
    """player_tracks.py output -> per player: time, state and box (NaN where the place is not known)."""
    def __init__(self, T):
        self.n = int(T.get('n_frames_in') or 0)
        fr = [f for f in T.get('frames', []) if isinstance(f, dict) and finite(f.get('t'))]
        if not self.n:
            self.n = int(round(max([f['t'] for f in fr] + [0]) * FPS)) + 2
        self.t = np.array([f['t'] for f in fr], float)
        self.state, self.box = {}, {}
        for p in PLAYERS:
            st, bx = [], np.full((len(fr), 4), np.nan)
            for i, f in enumerate(fr):
                s = (f.get('players') or {}).get(p) or {}
                b = s.get('box')
                ok = isinstance(b, (list, tuple)) and len(b) == 4 and finite(*b) and b[2] > b[0] and b[3] > b[1]
                state = s.get('state', 'gap') if ok or s.get('state') in ('out', 'gap', 'unsure') else 'gap'
                st.append(state)
                if ok and state in KNOWN:
                    bx[i] = [max(0.0, b[0]), b[1], min(float(W4), b[2]), b[3]]
                    if bx[i, 2] <= bx[i, 0]: bx[i] = np.nan; st[-1] = 'gap'
            self.state[p], self.box[p] = st, bx
        pr = T.get('pair') if isinstance(T.get('pair'), dict) else {}
        pairs = [pr.get('near'), pr.get('far')] if pr.get('near') and pr.get('far') else (T.get('pairs_from_players_file') or [])
        self.pairs = [frozenset(str(v) for v in q) for q in pairs if isinstance(q, (list, tuple)) and len(q) == 2]

    def partner(self, p):
        """The other player of p's pair (from the tracks file), or None."""
        for q in self.pairs:
            if p in q: return next(iter(q - {p}), None)
        return None

    def known_all(self, p, a, b):
        """Is the place of p known on every track frame of [a, b] (and on one at least)?"""
        m = (self.t >= a - 1e-6) & (self.t <= b + 1e-6)
        return bool(m.any()) and bool(np.isfinite(self.box[p][m]).all())

    def at(self, p, t):
        """(state, box or None) of player p at the track frame nearest t."""
        if p not in PLAYERS or not len(self.t) or not finite(t): return 'gap', None
        i = int(np.argmin(np.abs(self.t - t)))
        if abs(self.t[i] - t) > 0.1: return 'gap', None
        b = self.box[p][i]
        return self.state[p][i], (None if not np.isfinite(b).all() else b)

    def union(self, p, a, b):
        """Union of the known boxes of p in [a, b], or None."""
        m = (self.t >= a - 1e-6) & (self.t <= b + 1e-6)
        bx = self.box[p][m]; bx = bx[np.isfinite(bx).all(1)]
        if not len(bx): return None
        return np.array([bx[:, 0].min(), bx[:, 1].min(), bx[:, 2].max(), bx[:, 3].max()])


def interval(box, w, margin=MARGIN, share=1.0):
    """Window left edges [lo, hi] that hold the middle `share` of box (with margin when possible, else 0), or None."""
    if box is None: return None
    x0, x1 = float(box[0]), float(box[2])
    cut = (1 - share) / 2 * (x1 - x0); x0, x1 = x0 + cut, x1 - cut
    for m in (margin, 0.0):
        lo, hi = max(0.0, x1 + m - w), min(float(W4 - w), x0 - m)
        if lo <= hi: return (lo, hi)
    return None


def span_of(entry, n_clip):
    """-> (serve time, dead time, first frame, last frame) in clip time / clip frames."""
    off = entry.get('film_offset_s')
    ts, td = entry.get('serve_t'), entry.get('dead_t')
    if not finite(off, ts, td): raise ValueError('serve_t, dead_t and film_offset_s must be finite numbers')
    ts, td = ts - off, td - off
    if td < ts: raise ValueError('dead_t is before serve_t')
    n0 = max(0, int(round((ts - LEAD) * FPS))); n1 = min(n_clip - 1, int(round((td + TAIL) * FPS)))
    if n1 < n0 or ts * FPS > n_clip: raise ValueError('the point is not inside the clip')
    return ts, td, n0, n1


def evidence(T, hits, serve_t, server, w, t0, t1):
    """-> (serve dict, events, skipped). An event: t, players, why, box, full=(lo,hi)|None, mid=(lo,hi)|None."""
    hs = [h for h in (hits or {}).get('hits', []) if isinstance(h, dict) and finite(h.get('t_clip'))]
    hs.sort(key=lambda h: h['t_clip'])
    events, skipped = [], []
    srv = str(server) if str(server) in PLAYERS else None
    sbox = T.union(srv, t0, serve_t + SERVE_POST) if srv else None
    serve = {'t': serve_t, 'player': server, 'state_at_serve': T.at(srv, serve_t)[0] if srv else 'gap',
             'box': None if sbox is None else [round(float(v), 1) for v in sbox],
             'full': interval(sbox, w), 'mid': interval(sbox, w, share=0.6)}
    for h in hs:
        t = float(h['t_clip']); p = str(h.get('player')); q = str(h.get('alt')) if str(h.get('alt')) in PLAYERS else None
        rec = {'t': round(t, 3), 't_raw': t, 'player': int(p) if p in PLAYERS else None}
        if t < t0 - 1e-9 or t > t1 + 1e-9:
            continue   # outside the span of the point: not part of this plan
        if p not in PLAYERS:
            skipped.append({**rec, 'why': f'the hitter {p!r} is not a player 1-4'}); continue
        if t <= serve_t + SERVE_POST and p == srv:
            continue   # the serve itself (and the server's bounces before it): held by the serve rule
        if h.get('state') == 'sure':
            players, how = [p], 'sure hit'
        else:
            players, how = None, None
            why = 'unsure hit; no alt'
            if q and q != T.partner(p):
                why = f'unsure hit; alt {q} is not the partner of player {p} in the tracks file'
            elif q:
                if T.known_all(p, t - PRE, t + POST) and T.known_all(q, t - PRE, t + POST):   # both, on every frame
                    ba, bb = T.union(p, t - PRE, t + POST), T.union(q, t - PRE, t + POST)
                    if max(ba[2], bb[2]) - min(ba[0], bb[0]) <= w - 2 * MARGIN:
                        players, how = [p, q], 'unsure hit; both partners fit in one window'
                    else:
                        why = 'unsure hit; the partners stand apart'
                else:
                    why = 'unsure hit; the place of a partner is not known on every frame of the stroke'
            if players is None:
                skipped.append({**rec, 'alt': int(q) if q else None, 'still': True,
                                'why': why + ': no target, and no move during the flight to this hit'})
                continue
        boxes, hit, bad = [], [], None
        for r in players:
            st, bh = T.at(r, t)
            b = T.union(r, t - PRE, t + POST)
            if st not in KNOWN or b is None or bh is None:
                bad = f'the place of player {r} is {st} at the hit: no target'; break
            boxes.append(b); hit.append(bh)
        if bad:
            skipped.append({**rec, 'why': bad}); continue
        box = np.array([min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)])
        bhit = np.array([min(b[0] for b in hit), 0.0, max(b[2] for b in hit), 0.0])
        events.append({'t': t, 'players': [int(r) for r in players], 'why': how, 'box': box, 'bhit': bhit,
                       'full': interval(box, w), 'mid': interval(box, w, share=0.6)})
    return serve, events, skipped


# ---------- the motion ----------

def mj(u):
    """Minimum-jerk curve 0..1 for u in 0..1."""
    u = np.clip(u, 0.0, 1.0)
    return u ** 3 * (10 - 15 * u + 6 * u * u)


def move_time(d, vmax, amax):
    """The shortest time of a minimum-jerk move of |d| px under vmax and amax (inf when a limit is 0)."""
    d = np.abs(np.asarray(d, float))
    with np.errstate(divide='ignore', invalid='ignore'):
        tv = np.where(d == 0, 0.0, MJ_V * d / vmax) if vmax > 0 else np.where(d == 0, 0.0, np.inf)
        ta = np.where(d == 0, 0.0, np.sqrt(MJ_A * d / amax)) if amax > 0 else np.where(d == 0, 0.0, np.inf)
    return np.maximum(tv, ta)


def inside(iv, x):
    """x in the interval iv, to the rounding of x in the plan file (X_DEC decimals)."""
    e = 10 ** -X_DEC
    return np.zeros(np.shape(x), bool) if not iv else (np.asarray(x) >= iv[0] - e) & (np.asarray(x) <= iv[1] + e)


def hold_cost(ev, x):
    """Cost of event ev for window left edges x (array)."""
    x = np.asarray(x, float); c = np.full(x.shape, C_MISS)
    c = np.where(inside(ev['mid'], x), C_PART, c)
    return np.where(inside(ev['full'], x), 0.0, c)


# ---------- the plan ----------

def plan(T, hits, entry, preset='calm', over=None, width=W_B):
    """-> plan dict (see module doc). entry: a points-file entry."""
    if preset not in PRESETS: raise ValueError(f'preset must be one of {list(PRESETS)}')
    P = dict(PRESETS[preset]); P.update(over or {})
    check_params(P, width)
    w = float(width); XM = float(W4 - w)
    serve_t, dead_t, n0, n1 = span_of(entry, T.n)
    t0, t1 = n0 / FPS, n1 / FPS
    serve, events, skipped = evidence(T, hits, serve_t, entry.get('server'), w, t0, t1)
    ev = [e for e in events if e['t'] - PRE > t0]
    for e in events:
        if e['t'] - PRE <= t0: skipped.append({'t': round(e['t'], 3), 't_raw': e['t'], 'player': e['players'][0], 'why': 'its stroke starts before the plan'})
    # the places: a grid, its end, the middle and the exact edges of every interval
    X = [np.arange(0.0, XM, GRID), [XM, XM / 2]]
    for iv in [serve['full'], serve['mid']] + [e[k] for e in ev for k in ('full', 'mid')]:
        if iv: X.append(list(iv))
    X = np.unique(np.round(np.clip(np.concatenate([np.asarray(v, float) for v in X]), 0, XM), 6))
    if serve['full']:
        start_ok = inside(serve['full'], X)
    elif serve['mid']:
        start_ok = inside(serve['mid'], X)
    else:
        start_ok = np.isclose(X, XM / 2)
    K = len(ev)
    t_all = sorted(float(h['t_clip']) for h in (hits or {}).get('hits', []) if isinstance(h, dict) and finite(h.get('t_clip')))
    still = []
    for k in skipped:
        if not k.get('still'): continue
        before = [t for t in t_all if t < k['t_raw'] - 1e-9]   # raw times: a rounded time must not count as "before itself"
        still.append((max(before[-1] if before else -math.inf, k['t_raw'] - FLIGHT_MAX), k['t_raw'] + STILL_S))
    t_end = [serve_t + SERVE_POST] + [e['t'] + POST for e in ev]
    t_beg = [t0] + [e['t'] - PRE for e in ev]
    H = [np.where(start_ok, 0.0, np.inf)] + [hold_cost(e, X) for e in ev]
    tail = [np.zeros(len(X)) for _ in range(K + 1)]
    for k in range(K - 1, -1, -1): tail[k] = tail[k + 1] + H[k + 1]
    nP = len(X); INF = np.inf
    cost = np.full((K + 1, 3, nP), INF); lstart = np.full((K + 1, 3, nP), -INF)
    back = {}
    cost[0, 0] = H[0]
    D = X[None, :] - X[:, None]; AD = np.abs(D); DIRB = np.sign(D).astype(int)
    Treq = move_time(AD, P['VMAX'], P['AMAX'])
    motion = P['LAMBDA'] * AD / w + P['C_MOVE']
    for k in range(1, K + 1):
        js = [j for j in range(k) if ev[k - 1]['t'] - (ev[j - 1]['t'] if j else serve_t) <= 10.0] or [k - 1]
        for j in js:
            mids = list(range(j + 1, k))
            avail = t_beg[k] - t_end[j]
            inter = sum((H[i] for i in mids), np.zeros(nP))
            for da in range(3):
                Ca = cost[j, da]
                if not np.isfinite(Ca).any(): continue
                tot = Ca + inter + H[k]                                    # stay
                better = np.where(tot < cost[k, da] - 1e-12)[0]
                for i in better:
                    cost[k, da, i] = tot[i]; lstart[k, da, i] = lstart[j, da, i]; back[(k, da, i)] = (j, da, i, None)
                if avail <= 0: continue
                feas = (AD >= max(P['DEAD'], 1e-6)) & (Treq <= avail + 1e-9)
                if not feas.any(): continue
                Tm = np.maximum(Treq, min(avail, P['T_EASY'])); Tm = np.where(feas, np.minimum(Tm, avail), 1.0)
                prev_dir = (0, 1, -1)[da]
                for timing in ('late', 'early'):
                    s = (t_beg[k] - Tm) if timing == 'late' else np.full_like(Tm, t_end[j])
                    turn = (prev_dir != 0) & (DIRB != prev_dir)
                    ok = feas & (~turn | (s - lstart[j, da][:, None] >= P['TURN_GAP'] - 1e-9))
                    for (ua, ub) in still:
                        ok &= ~((s < ub) & (s + Tm > ua))
                    if not ok.any(): continue
                    ic = np.zeros_like(D)
                    for i in mids:                                        # (a) no worse than a stay
                        e = ev[i - 1]; worst = np.zeros_like(D)
                        for tau in (e['t'] - PRE, e['t'], e['t'] + POST):
                            worst = np.maximum(worst, hold_cost(e, X[:, None] + D * mj((tau - s) / Tm)))
                        ok &= ~(worst > H[i][:, None] + 1e-9)
                        ic += worst
                    # (b) never away from the next target. The window moves one way and the box is fixed, so if the
                    # move goes away from target e at any time while e is the next target, it does so at the last
                    # such time (the window is furthest along then): test there, exactly, for every target.
                    # The path moves from the first frame after s; the measure sees that step at the frame before it
                    # (frame-floored s), and its next hit is the first hit at or after that frame.
                    prev_t = -np.inf; s_fl = np.floor(s * FPS + 1e-9) / FPS - 1e-9
                    for i in mids + [k]:
                        e = ev[i - 1]
                        a_, b_ = np.maximum(prev_t, s_fl), np.minimum(e['t'], s + Tm)
                        prev_t = e['t']
                        pos = X[:, None] + D * mj((b_ - s) / Tm)
                        cx = (e['bhit'][0] + e['bhit'][2]) / 2 - (pos + w / 2)
                        ok &= ~((b_ > a_) & ~inside(e['full'], pos) & (D * cx < 0))
                    if not ok.any(): continue
                    tot = Ca[:, None] + motion + P['C_TURN'] * turn + ic + H[k][None, :]
                    tot = np.where(ok, tot, INF)
                    for db, sgn in ((1, 1), (2, -1)):
                        m = np.where(DIRB == sgn, tot, INF)
                        ia = np.argmin(m, axis=0); best = m[ia, np.arange(nP)]
                        for ib in np.where(best < cost[k, db] - 1e-12)[0]:
                            a = ia[ib]
                            cost[k, db, ib] = best[ib]; lstart[k, db, ib] = s[a, ib]
                            back[(k, db, ib)] = (j, da, a, (float(s[a, ib]), float(Tm[a, ib]), timing))
    best, arg = INF, None
    for k in range(K + 1):
        for d in range(3):
            c = cost[k, d] + tail[k] + 1e-4 * np.abs(X - XM / 2) / w   # a tiny preference for the middle among equal costs
            i = int(np.argmin(c))
            if c[i] < best: best, arg = c[i], (k, d, i)
    path, node = [], arg
    while node is not None:
        k, d, i = node; b = back.get(node)
        path.append((k, i, b[3] if b else None))
        node = (b[0], b[1], b[2]) if b else None
    path.reverse()
    x0 = float(X[path[0][1]])
    moves = []
    for (k, i, mv), (kp, ip, _) in zip(path[1:], path[:-1]):
        if mv is None: continue
        s, Tm, timing = mv
        moves.append({'t0': round(s, 4), 't1': round(s + Tm, 4), 'x0': float(X[ip]), 'x1': float(X[i])})
    tt = np.arange(n0, n1 + 1) / FPS
    x = path_x(tt, x0, moves, XM)
    for q, m in enumerate(moves):   # the reason: the targets that this move holds and the old place did not
        t_next = moves[q + 1]['t0'] if q + 1 < len(moves) else math.inf
        gain = []
        for e in ev:
            if not (m['t0'] <= e['t'] < t_next): continue
            now = float(hold_cost(e, [x_at(x, n0, e['t'] + dt) for dt in (-PRE, 0, POST)]).max())
            if now < float(hold_cost(e, [m['x0']])[0]):
                gain.append({'t': round(e['t'], 3), 'players': e['players'], 'why': e['why'], 'held': 'full' if now == 0 else 'middle 60%'})
        m['holds'] = gain
        m['reason'] = ('to hold ' + '; '.join(f"player {'+'.join(map(str, g['players']))} at {g['t']:.2f} s ({g['why']}, {g['held']})" for g in gain)
                       if gain else 'no target gains (should not happen)')
    nodes = {k for k, _, _ in path}
    out_ev = []
    for q, e in enumerate(ev, 1):
        c = float(hold_cost(e, [x_at(x, n0, e['t'] + dt) for dt in (-PRE, 0, POST)]).max())
        out_ev.append({'t': round(e['t'], 3), 'players': e['players'], 'why': e['why'], 'box': [round(float(v), 1) for v in e['box']],
                       'stop': q in nodes, 'held': {0.0: 'full', C_PART: 'middle 60%'}.get(c, 'no')})
    serve_out = {k: v for k, v in serve.items() if k not in ('full', 'mid')}
    serve_out['held'] = serve_hold(T, serve.get('player'), x, n0, serve_t, w)
    serve_out['still_before_serve_end'] = bool(np.ptp(x[:max(1, int(math.floor((serve_t + SERVE_POST) * FPS + 1e-9)) - n0 + 1)]) == 0)
    return {'point': entry.get('point'), 'preset': preset, 'limits': limits_doc(P, w), 'fps': FPS, 'w': w, 'h': H4, 'x_max': XM,
            'frame0': n0, 'n_frames': len(x), 'clip_frames': T.n, 't0': round(t0, 4), 't1': round(t1, 4),
            'serve': serve_out, 'x0': x0, 'moves': moves, 'events': out_ev,
            'skipped': sorted([{k: v for k, v in s_.items() if k != 't_raw'} for s_ in skipped], key=lambda s_: s_['t']),
            'check': check_limits(x, P), 'x': [round(float(v), X_DEC) for v in x]}


def serve_hold(T, server, x, n0, serve_t, w):
    """What the finished path does with the server, frame by frame from the first frame to SERVE_POST after the serve.
    `full` only when the server's place is known at the serve and on every frame of the span."""
    p = str(server)
    n_end = min(len(x) - 1, int(math.floor((serve_t + SERVE_POST) * FPS + 1e-9)) - n0)
    full = mid = known = 0; n = n_end + 1
    for i in range(0, n):
        st, b = T.at(p, (n0 + i) / FPS)
        if b is None: continue
        known += 1; xi = x[i]; cut = 0.2 * (b[2] - b[0])
        full += b[0] >= xi - TOL and b[2] <= xi + w + TOL
        mid += b[0] + cut >= xi - TOL and b[2] - cut <= xi + w + TOL
    st_s, b_s = T.at(p, serve_t)
    if b_s is None or known < n:
        at = '' if b_s is not None else f'the place of the server is {st_s} at the serve; '
        return f'not measured: {at}known in {known} of {n} frames of the serve span (full in {full}, middle 60% in {mid})'
    if full == known: return 'full'
    if mid == known: return f'middle 60% (full in {full} of {known} frames)'
    return f'no: full in {full} of {known} frames, middle 60% in {mid}'


def path_x(tt, x0, moves, XM):
    x = np.full(len(tt), float(x0))
    for m in moves:
        T = m['t1'] - m['t0']
        if T <= 0: continue
        sel = tt >= m['t0']
        x[sel] = m['x0'] + (m['x1'] - m['x0']) * mj((tt[sel] - m['t0']) / T)
    return np.clip(np.nan_to_num(x, nan=x0), 0.0, XM)


def x_at(x, n0, t):
    i = int(round(t * FPS)) - n0; return float(x[min(max(i, 0), len(x) - 1)])


def limits_doc(P, w):
    def two(v, unit):
        f = math.isfinite(v)
        return {unit: round(v, 1) if f else None, unit.replace('px', 'W'): round(v / w, 3) if f else None}
    return {'VMAX': two(P['VMAX'], 'px/s'), 'AMAX': two(P['AMAX'], 'px/s^2'), 'DEAD': two(P['DEAD'], 'px'),
            'TURN_GAP_s': P['TURN_GAP'], 'T_EASY_s': P['T_EASY'], 'LAMBDA': P['LAMBDA'], 'C_MOVE': P['C_MOVE'], 'C_TURN': P['C_TURN']}


# ---------- the calm numbers of a path (the plan's own check and the measure) ----------

RUN_GAP = 3   # frames: a still gap this short inside a move (x rounded to X_DEC decimals at the slow ends) does not split it


def runs_of(x):
    """Moves of a path: maximal runs of frames where x changes in one direction (a still gap of RUN_GAP frames or fewer
    inside does not split a run; a change of direction always does) -> [(first frame, last frame + 1, direction)]."""
    x = np.asarray(x, float); dx = np.diff(x); sg = np.where(np.abs(dx) > 1e-9, np.sign(dx), 0).astype(int)
    out, i = [], 0
    while i < len(sg):
        if not sg[i]: i += 1; continue
        d, j = sg[i], i
        while True:
            q = j + 1
            while q < len(sg) and sg[q] == 0 and q - j <= RUN_GAP: q += 1
            if q < len(sg) and sg[q] == d and q - j <= RUN_GAP + 1: j = q
            else: break
        out.append((i, j + 1, int(d))); i = j + 1
    return out


def calm_numbers(x, fps=FPS):
    x = np.asarray(x, float)
    if len(x) < 1 or not np.isfinite(x).all(): raise ValueError('a path needs at least one finite x')
    v = np.diff(x) * fps; a = np.diff(v) * fps
    runs = runs_of(x)
    turns, gaps = [], []
    for q in range(1, len(runs)):
        if runs[q][2] != runs[q - 1][2]:
            turns.append(runs[q][0] / fps); gaps.append((runs[q][0] - runs[q - 1][0]) / fps)
    dur = len(x) / fps; dist = float(np.abs(np.diff(x)).sum())
    return {'max_speed_px_s': round(float(np.abs(v).max()) if len(v) else 0.0, 2),
            'max_speed_W_s': None, 'max_acc_px_s2': round(float(np.abs(a).max()) if len(a) else 0.0, 2),
            'turns': len(turns), 'turn_times': [round(t, 2) for t in turns],
            'min_turn_gap_s': round(min(gaps), 3) if gaps else None,   # each turn: from the start of the move before it
            'moves': len(runs), 'distance_px': round(dist, 1), 'distance_per_10s_px': round(dist / dur * 10, 1) if dur else 0.0,
            'runs': [(i / fps, j / fps, d, float(x[j] - x[i])) for i, j, d in runs]}


def check_limits(x, P):
    """Measure the path against the preset's limits again. Slack: 1% and the rounding of x to X_DEC decimals."""
    c = calm_numbers(x)
    r = 10 ** -X_DEC
    ok_v = c['max_speed_px_s'] <= P['VMAX'] * 1.01 + 2 * r * FPS
    ok_a = c['max_acc_px_s2'] <= P['AMAX'] * 1.01 + 4 * r * FPS ** 2
    ok_t = c['min_turn_gap_s'] is None or c['min_turn_gap_s'] >= P['TURN_GAP'] - 2 / FPS
    small = [rn for rn in c['runs'] if abs(rn[3]) < P['DEAD'] - 2 * r]
    return {'speed_ok': bool(ok_v), 'acc_ok': bool(ok_a), 'turn_gap_ok': bool(ok_t), 'dead_band_ok': not small,
            'finite': bool(np.isfinite(x).all()),
            **{k: c[k] for k in ('max_speed_px_s', 'max_acc_px_s2', 'turns', 'min_turn_gap_s', 'moves')}}


def limits_ok(PL):
    return all(PL['check'][k] for k in ('speed_ok', 'acc_ok', 'turn_gap_ok', 'dead_band_ok', 'finite'))


# ---------- baselines ----------

def baseline(kind, T, entry, truth=None, width=W_B):
    w = float(width); XM = float(W4 - w)
    serve_t, dead_t, n0, n1 = span_of(entry, T.n)
    N = n1 - n0 + 1; tt = np.arange(n0, n1 + 1) / FPS
    if kind == 'centre':
        x = np.full(N, XM / 2)
    elif kind == 'oracle':   # no limits: jumps to each true hitter (his boxes over the stroke) half way between two strokes
        if not truth or not isinstance(truth.get('hits'), list): raise ValueError('the oracle needs a truth file (--truth)')
        hs = sorted([h for h in truth['hits'] if finite(h.get('t_clip')) and tt[0] - 1e-9 <= h['t_clip'] <= tt[-1] + 1e-9], key=lambda h: h['t_clip'])
        cur, pts = XM / 2, []
        for h in hs:
            t = h['t_clip']; p = str(h['player']); st, b = T.at(p, t)
            if st not in KNOWN or b is None: continue
            a_, b_ = (tt[0], t + SERVE_POST) if h.get('kind') == 'serve' else (t - PRE, t + POST)
            u = T.union(p, a_, b_)
            iv = interval(u, w) or interval(u, w, share=0.6) or interval(b, w)
            if iv is None: continue
            nx = min(max(cur, iv[0]), iv[1]); pts.append((a_, b_, nx)); cur = nx
        x = np.full(N, pts[0][2] if pts else XM / 2)
        for q in range(1, len(pts)):
            x[tt >= (pts[q - 1][1] + pts[q][0]) / 2] = pts[q][2]
    else:
        raise ValueError('kind must be centre or oracle')
    return {'point': entry.get('point'), 'preset': f'baseline-{kind}', 'fps': FPS, 'w': w, 'h': H4, 'x_max': XM, 'frame0': n0,
            'n_frames': N, 'clip_frames': T.n, 't0': round(n0 / FPS, 4), 't1': round(n1 / FPS, 4), 'moves': [],
            'x': [round(float(v), X_DEC) for v in x]}


# ---------- the measure (plan, tracks and truth only) ----------

def held_over(T, p, x, n0, w, a, b):
    """Is the box of p fully (and its middle 60%) inside the window at every frame of [a, b]?
    A frame where the place of p is not known is not measured, and a span with such a frame is not held.
    -> (full, mid, frames with a known place, frames)."""
    full = mid = True; known = n_all = 0
    for n in range(int(math.ceil(a * FPS - 1e-9)), int(math.floor(b * FPS + 1e-9)) + 1):
        i = n - n0
        if i < 0 or i >= len(x): continue
        n_all += 1
        st, bx = T.at(p, n / FPS)
        if bx is None or st not in KNOWN:
            full = mid = False; continue
        known += 1; xi = x[i]; cut = 0.2 * (bx[2] - bx[0])
        full &= bool(bx[0] >= xi - TOL and bx[2] <= xi + w + TOL)
        mid &= bool(bx[0] + cut >= xi - TOL and bx[2] - cut <= xi + w + TOL)
    return full and n_all > 0, mid and n_all > 0, known, n_all


def measure_clip(PL, T, truth):
    x = np.asarray(PL.get('x') or [], float)
    if not len(x): raise ValueError('the plan has no x')
    if not np.isfinite(x).all(): raise ValueError('the plan has a non-finite x')
    w = float(PL.get('w', W_B)); n0 = int(PL.get('frame0', 0)); t0, t1 = n0 / FPS, (n0 + len(x) - 1) / FPS
    rows, outside = [], 0
    for h in sorted([h for h in truth.get('hits', []) if finite(h.get('t_clip'))], key=lambda h: h['t_clip']):
        t = h['t_clip']
        if t < t0 - 1e-9 or t > t1 + 1e-9: outside += 1; continue
        p = str(h['player']); st, b = T.at(p, t)
        r = {'t': t, 'player': h['player'], 'end': h.get('end'), 'serve': h.get('kind') == 'serve', 'state': st}
        if st not in KNOWN or b is None:
            r.update(measured=False, span_measured=False, full=False, mid=False, full_at_hit=False, mid_at_hit=False)
        else:
            xw = x_at(x, n0, t); cut = 0.2 * (b[2] - b[0])
            r['measured'] = True
            r['full_at_hit'] = bool(b[0] >= xw - TOL and b[2] <= xw + w + TOL)
            r['mid_at_hit'] = bool(b[0] + cut >= xw - TOL and b[2] - cut <= xw + w + TOL)
            a_, b_ = (t0, t + SERVE_POST) if r['serve'] else (t - PRE, t + POST)
            r['full'], r['mid'], kn, na = held_over(T, p, x, n0, w, a_, b_)
            r['span_measured'] = kn == na; r['span_frames_known'] = [kn, na]
            r['box'] = [round(float(b[0])), round(float(b[2]))]; r['window'] = [round(xw), round(xw + w)]
        rows.append(r)
    calm = calm_numbers(x)
    # wrong way: a move that, at any of its frames, goes away from the next true hitter while that hitter is outside
    wrong, wrong_list, not_meas, wrong_s = 0, [], 0, 0.0
    for (a, b, d, dx) in calm['runs']:
        ia, ib = int(round(a * FPS)), int(round(b * FPS))
        bad, unk = [], False
        for i in range(ia, ib):
            v = x[i + 1] - x[i]
            if abs(v) <= 1e-9: continue
            nxt = next((r for r in rows if r['t'] >= (n0 + i) / FPS - 1e-9), None)
            if nxt is None: continue
            if not nxt['measured']: unk = True; continue
            bx = nxt['box']; xi = x[i]
            if bx[0] >= xi - TOL and bx[1] <= xi + w + TOL: continue
            if v * (((bx[0] + bx[1]) / 2) - (xi + w / 2)) < 0: bad.append((i, nxt))
        if bad:
            wrong += 1; wrong_s += len(bad) / FPS
            wrong_list.append({'move_s': [round(t0 + a, 2), round(t0 + b, 2)], 'dx': round(dx), 'away_s': round(len(bad) / FPS, 2),
                               'next_hits': sorted({(r['t'], r['player']) for _, r in bad})})
        elif unk:
            not_meas += 1
    calm.pop('runs'); calm['max_speed_W_s'] = round(calm['max_speed_px_s'] / w, 3)
    return {'rows': rows, 'outside_plan': outside, 'calm': calm, 'wrong_way': wrong, 'wrong_way_s': round(wrong_s, 2),
            'wrong_way_moves': wrong_list, 'wrong_way_not_measured': not_meas}


def hold_summary(rows):
    def grp(sel):
        r = [x for x in rows if sel(x)]; m = [x for x in r if x['measured']]
        return {'n': len(r), 'measured': len(m), 'span_not_measured': sum(not x['span_measured'] for x in m),
                'full': sum(x['full'] for x in r), 'mid60': sum(x['mid'] for x in r), 'full_at_hit': sum(x['full_at_hit'] for x in r)}
    return {'all': grp(lambda r: True), 'near': grp(lambda r: r['end'] == 'near' and not r['serve']),
            'far': grp(lambda r: r['end'] == 'far' and not r['serve']), 'serve': grp(lambda r: r['serve'])}


def cell(g):
    if not g['n']: return '-'
    return f"{g['full']}/{g['n']} ({g['measured']} meas.; span {g['span_not_measured']}; mid {g['mid60']}; at hit {g['full_at_hit']})"


def measure(a):
    trip = a.files
    if len(trip) % 3: raise SystemExit('give PLAN TRACKS TRUTH in groups of three')
    res, allrows, lines = {'clips': []}, [], []
    tot = {'max_speed_px_s': 0, 'max_acc_px_s2': 0, 'turns': 0, 'moves': 0, 'distance_px': 0.0, 'seconds': 0.0, 'min_turn_gap_s': None,
           'wrong_way': 0, 'wrong_way_not_measured': 0}
    for q in range(0, len(trip), 3):
        PL = json.load(open(trip[q])); T = Tracks(json.load(open(trip[q + 1]))); TR = json.load(open(trip[q + 2]))
        m = measure_clip(PL, T, TR); h = hold_summary(m['rows']); allrows += m['rows']; c = m['calm']
        res['clips'].append({'plan': trip[q], 'truth': trip[q + 2], 'hold': h, **{k: m[k] for k in m if k != 'rows'}, 'hits': m['rows']})
        for k in ('turns', 'moves', 'distance_px'): tot[k] += c[k]
        tot['max_speed_px_s'] = max(tot['max_speed_px_s'], c['max_speed_px_s']); tot['max_acc_px_s2'] = max(tot['max_acc_px_s2'], c['max_acc_px_s2'])
        tot['seconds'] += len(PL['x']) / FPS; tot['wrong_way'] += m['wrong_way']; tot['wrong_way_not_measured'] += m['wrong_way_not_measured']
        if c['min_turn_gap_s'] is not None:
            tot['min_turn_gap_s'] = c['min_turn_gap_s'] if tot['min_turn_gap_s'] is None else min(tot['min_turn_gap_s'], c['min_turn_gap_s'])
        lines.append(row_md(os.path.basename(trip[q]), h, c, m['wrong_way'], m['wrong_way_not_measured']))
    tot['distance_per_10s_px'] = round(tot['distance_px'] / tot['seconds'] * 10, 1) if tot['seconds'] else 0
    th = hold_summary(allrows)
    res['total'] = {'hold': th, 'calm': tot}
    lines.append(row_md('TOTAL', th, tot, tot['wrong_way'], tot['wrong_way_not_measured']))
    md = (TABLE_HEAD + '\n'.join(lines) + '\n')
    print(md)
    if a.out:
        open(a.out + '.md', 'w').write(md)
        json.dump(res, open(a.out + '.json', 'w'), indent=1, allow_nan=False)
    return res


TABLE_HEAD = ("Each cell: hits fully held over the stroke (from PRE before to POST after the hit; the serve from the first frame "
              "of the plan to SERVE_POST after it) / hits; meas. = hits whose hitter has a known box at the hit (a hit not "
              "measured counts as not held); span = of those, hits with a frame of the span where the hitter's place is not "
              "known (not held: that frame is not measured); mid = middle 60% held over the stroke; at hit = fully held at "
              "the hit time only (the old number). Column 'span not fully measured' = span of all hits.\n\n"
              "| plan | all | near (no serve) | far (no serve) | serve | span not fully measured | max v px/s | max a px/s2 | turns | min turn gap s | moves | px per 10 s | wrong way | wrong way not measured |\n"
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n")


def row_md(name, h, c, ww, wn):
    return (f"| {name} | {cell(h['all'])} | {cell(h['near'])} | {cell(h['far'])} | {cell(h['serve'])} | {h['all']['span_not_measured']} | {c['max_speed_px_s']} | "
            f"{c['max_acc_px_s2']} | {c['turns']} | {c['min_turn_gap_s']} | {c['moves']} | {c.get('distance_per_10s_px')} | {ww} | {wn} |")


# ---------- the points file ----------

def load_point(points_path, name):
    d = json.load(open(points_path)); base = os.path.dirname(os.path.dirname(os.path.abspath(points_path)))
    for e in d.get('points', []):
        if e.get('point') == name:
            return e, base
    raise ValueError(f'point {name!r} is not in {points_path}')


def hits_for(F, hits_dir, e):
    """The hits file of a point: hits-point-<name>.json in hits_dir, else the clip's file in F/hits (old)."""
    p = os.path.join(hits_dir, f"hits-point-{e['point']}.json") if hits_dir else None
    if p and os.path.exists(p): return p
    clip = os.path.basename(e['tracks']).split('.')[0].split('-')[-1]
    return os.path.join(F, 'hits', f'hits-clip-{clip}.json')


def truth_for(F, e):
    p = os.path.join(F, 'truth', 'hits-dev', f"hits-point-{e['point']}.json")
    if os.path.exists(p): return p
    clip = os.path.basename(e['tracks']).split('.')[0].split('-')[-1]
    return os.path.join(F, 'truth', 'hits-dev', f'hits-clip-{clip}.json')


# ---------- trade table ----------

def trade(a):
    F = a.dir; names = a.points.split(',')
    data = {}
    for n in names:
        e, _ = load_point(os.path.join(F, 'reel', 'points-v1.json'), n)
        data[n] = (Tracks(json.load(open(os.path.join(F, e['tracks'])))), json.load(open(hits_for(F, a.hits_dir, e))), e,
                   json.load(open(truth_for(F, e))))
    vs = [0, 150, 300, 450, 700, 1000, 1500, 2500, math.inf]
    out, md = {'hits': {n: hits_for(F, a.hits_dir, data[n][2]) for n in names}}, []
    for pre in ('calm', 'follow'):
        ratio = PRESETS[pre]['AMAX'] / PRESETS[pre]['VMAX']
        md.append(f"\n### preset {pre}: VMAX varied, AMAX = {ratio:.2f} x VMAX, the other limits as the preset "
                  f"(DEAD {PRESETS[pre]['DEAD']:.0f} px, TURN_GAP {PRESETS[pre]['TURN_GAP']} s); window {a.width:.0f} px\n\n"
                  "| VMAX px/s | W/s | all | near | near mid60 | far | serve | span not fully measured | max v | turns | moves | px per 10 s | wrong way |\n|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for v in vs:
            rows, turns, moves, dist, secs, vmax, ww = [], 0, 0, 0.0, 0.0, 0.0, 0
            for n in names:
                T, H, E, TR = data[n]
                PL = plan(T, H, E, pre, over={'VMAX': v, 'AMAX': v * ratio}, width=a.width)
                m = measure_clip(PL, T, TR)
                rows += m['rows']; turns += m['calm']['turns']; moves += m['calm']['moves']; dist += m['calm']['distance_px']
                secs += len(PL['x']) / FPS; vmax = max(vmax, m['calm']['max_speed_px_s']); ww += m['wrong_way']
            h = hold_summary(rows)
            out.setdefault(pre, {})['inf' if not math.isfinite(v) else str(v)] = {'hold': h, 'turns': turns, 'moves': moves, 'max_speed_px_s': vmax,
                                                                                  'px_per_10s': round(dist / secs * 10, 1), 'wrong_way': ww}
            f = lambda g, k='full': f"{g[k]}/{g['n']}"
            md.append(f"| {'no limit' if not math.isfinite(v) else v} | {'-' if not math.isfinite(v) else round(v / a.width, 2)} | {f(h['all'])} | {f(h['near'])} | "
                      f"{f(h['near'], 'mid60')} | {f(h['far'])} | {f(h['serve'])} | {h['all']['span_not_measured']} | {vmax} | {turns} | {moves} | {round(dist / secs * 10)} | {ww} |")
    for kind in ('centre', 'oracle'):
        rows, turns, moves, dist, secs = [], 0, 0, 0.0, 0.0
        for n in names:
            T, H, E, TR = data[n]
            PL = baseline(kind, T, E, TR, a.width); m = measure_clip(PL, T, TR)
            rows += m['rows']; turns += m['calm']['turns']; moves += m['calm']['moves']; dist += m['calm']['distance_px']; secs += len(PL['x']) / FPS
        h = hold_summary(rows); out[f'baseline-{kind}'] = {'hold': h, 'turns': turns, 'moves': moves, 'px_per_10s': round(dist / secs * 10, 1)}
        md.append(f"\nbaseline {kind}: all {h['all']['full']}/{h['all']['n']}, near {h['near']['full']}/{h['near']['n']} (mid60 {h['near']['mid60']}), "
                  f"far {h['far']['full']}/{h['far']['n']}, serve {h['serve']['full']}/{h['serve']['n']}; turns {turns}, jumps {moves}, px per 10 s {round(dist / secs * 10)}")
    text = '\n'.join(md) + '\n'
    print(text)
    if a.out:
        open(a.out + '.md', 'w').write(text); json.dump(out, open(a.out + '.json', 'w'), indent=1, allow_nan=False)


# ---------- plot ----------

def plot(a):
    import matplotlib; matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    T = Tracks(json.load(open(a.tracks))); TR = json.load(open(a.truth)) if a.truth else {'hits': []}
    plans = [json.load(open(p)) for p in a.plans]
    col = {'1': '#257de0', '2': '#f47230', '3': '#00b894', '4': '#d28e05'}
    fig, axs = plt.subplots(len(plans), 1, figsize=(14, 4.2 * len(plans)), sharex=True, squeeze=False)
    for ax, PL in zip(axs[:, 0], plans):
        n0 = PL.get('frame0', 0); x = np.asarray(PL['x']); t = (n0 + np.arange(len(x))) / FPS; w = PL['w']
        ax.fill_between(t, x, x + w, color='#999999', alpha=0.25, lw=0)
        ax.plot(t, x, color='#666666', lw=1); ax.plot(t, x + w, color='#666666', lw=1)
        sel = (T.t >= t[0]) & (T.t <= t[-1])
        for p in PLAYERS:
            b = T.box[p][sel]; cx = (b[:, 0] + b[:, 2]) / 2
            ax.plot(T.t[sel], cx, color=col[p], lw=1.2, alpha=0.9)
            i = np.where(np.isfinite(cx))[0]
            if len(i): ax.text(T.t[sel][i[-1]] + 0.2, cx[i[-1]], f'P{p}', color='#191919', fontsize=8, va='center')
        for h in TR['hits']:
            if not (t[0] <= h['t_clip'] <= t[-1]): continue
            st, b = T.at(str(h['player']), h['t_clip']); xw = x_at(x, n0, h['t_clip'])
            if b is None or st not in KNOWN:
                ax.plot([h['t_clip']], [3900], marker='x', color=col[str(h['player'])], ms=7); continue
            full = b[0] >= xw - TOL and b[2] <= xw + w + TOL
            ax.plot([h['t_clip']] * 2, [b[0], b[2]], color=col[str(h['player'])], lw=4, solid_capstyle='butt')
            ax.plot([h['t_clip']], [(b[0] + b[2]) / 2], marker='o' if full else 'X', ms=8, mfc='white' if full else '#ec4647', mec='#191919')
        for m in PL.get('moves', []):
            ax.axvspan(m['t0'], m['t1'], color='#6a4ce2', alpha=0.06, lw=0)
        ax.set_ylim(-100, 4000); ax.set_ylabel('4K column (px)')
        ttl = f"point {PL.get('point')} - {PL.get('preset', '')} - window {w:.0f} px"
        if 'check' in PL: ttl += f" - max {PL['check']['max_speed_px_s']} px/s, {PL['check']['moves']} moves, {PL['check']['turns']} turns"
        ax.set_title(ttl, loc='left', fontsize=10)
        ax.grid(axis='y', color='#e6e6e6', lw=0.6); ax.spines[['top', 'right']].set_visible(False)
    axs[-1, 0].set_xlabel('clip time (s)')
    fig.text(0.01, 0.005, 'Lines: middle of each player box (P1-P4, known places only). Bars: true hitter box at the truth hit; '
             'white dot = fully in the window at the hit, red X = not. x at the top: hitter has no known box. Violet bands: moves.', fontsize=8, color='#666666')
    fig.tight_layout(rect=(0, 0.02, 1, 1)); fig.savefig(a.out, dpi=110); print(a.out)


# ---------- commands ----------

def cmd_plan(a):
    e, base = load_point(a.points, a.point)
    tp_ = a.tracks or os.path.join(base, e['tracks']); Tj = json.load(open(tp_)); T = Tracks(Tj)
    H = json.load(open(a.hits))
    PL = plan(T, H, e, a.preset, width=a.width)
    PL['inputs'] = {'points': os.path.abspath(a.points), 'point': a.point, 'tracks': os.path.abspath(tp_), 'hits': os.path.abspath(a.hits),
                    'clip': os.path.join(base, e['clip'])}
    json.dump(PL, open(a.out, 'w'), indent=1, allow_nan=False)
    c = PL['check']
    print(f"{a.out}: frames {PL['frame0']}-{PL['frame0'] + PL['n_frames'] - 1}, x0 {PL['x0']:.0f}, {len(PL['moves'])} moves, max {c['max_speed_px_s']} px/s, "
          f"{c['max_acc_px_s2']} px/s2, {c['turns']} turns, serve {PL['serve']['held']}, held {sum(e_['held'] == 'full' for e_ in PL['events'])}/{len(PL['events'])} targets, "
          f"{len(PL['skipped'])} hits without target; limits ok: {limits_ok(PL)}")


def cmd_baseline(a):
    e, base = load_point(a.points, a.point)
    T = Tracks(json.load(open(a.tracks or os.path.join(base, e['tracks']))))
    PL = baseline(a.kind, T, e, json.load(open(a.truth)) if a.truth else None, a.width)
    json.dump(PL, open(a.out, 'w'), indent=1, allow_nan=False); print(a.out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0]); sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('plan'); p.add_argument('--points', required=True); p.add_argument('--point', required=True); p.add_argument('--hits', required=True)
    p.add_argument('--tracks'); p.add_argument('--preset', choices=list(PRESETS), default='calm'); p.add_argument('--width', type=float, default=W_B)
    p.add_argument('--out', required=True)
    b = sub.add_parser('baseline'); b.add_argument('kind', choices=['centre', 'oracle']); b.add_argument('--points', required=True); b.add_argument('--point', required=True)
    b.add_argument('--tracks'); b.add_argument('--truth'); b.add_argument('--width', type=float, default=W_B); b.add_argument('--out', required=True)
    m = sub.add_parser('measure'); m.add_argument('files', nargs='+'); m.add_argument('--out')
    t = sub.add_parser('trade'); t.add_argument('--dir', required=True); t.add_argument('--points', default='00a,00b,02,04a,04b'); t.add_argument('--hits-dir')
    t.add_argument('--width', type=float, default=W_B); t.add_argument('--out')
    g = sub.add_parser('plot'); g.add_argument('plans', nargs='+'); g.add_argument('--tracks', required=True); g.add_argument('--truth'); g.add_argument('--out', required=True)
    a = ap.parse_args()
    try:
        {'plan': cmd_plan, 'baseline': cmd_baseline, 'measure': measure, 'trade': trade, 'plot': plot}[a.cmd](a)
    except ValueError as err:
        raise SystemExit(f'error: {err}')


if __name__ == '__main__':
    main()
