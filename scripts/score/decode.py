"""The running score of a padel match from weak evidence for each point, held together by the rules of the game.

usage: decode.py <points.json> [final, e.g. "6-3 4-6 7-6"] [adv|golden|star]      (prints the decoded score)
       or import it: decode.decode(points, final=None, variant=None)

The film alone (final=None) is the main way to use it. A typed final score is an option, and nothing needs it.

The rules are an error-correcting code. Who serves, from which side, from which end of the court, when the server
changes and when the ends change: each of these follows from the score alone. A point list that breaks them is not
a possible match. This file finds the most probable match that the evidence allows.

The model (a hidden Markov model; one step for each detected point):
  - The hidden state before a point is the score (set, games, points of the game or the tie-break) and the
    configuration of the set: the team that serves first, the first server of each team, and the team at the near
    end at the start of the set (16 configurations). At a new set the team that serves first follows on from the last
    set with probability `pcont`, and the order inside each team is free.
  - Players break two rules, so these two are evidence and not hard rules. (1) They skip a change of ends that is due
    with chance `p_end_skip`: a habit of the match, one of three values, weighed by the evidence. They change where none
    is due with chance `p_end_late`. So a change that is seen is strong evidence that an odd game ended, and a change that
    is not seen proves almost nothing. (2) A team turns the order of its two servers with chance `p_order` at the end of a
    game (from the film alone only).
  - Before each detected point, 0, 1 or 2 real points may be missing (probability `pm` each). A detected point is
    false (a warm-up feed, a let, a second serve taken for a new point) with probability `pf`; a false point does
    not change the score. From the film alone nobody says how good the point finder was, so three pairs of `pm` and `pf` are
    tried (`finder`), and the evidence weighs them. There the rest of a game can also be missing as a whole (`p_lost`), which needs a
    long pause.
  - From the film alone the third set can also be one tie-break to 10 points (`super_tb`). The evidence chooses.
  - From the state follow: the server (player and team), the serve side (right on the first point of a game, then
    each point the other side; in a tie-break the same by the count of its points), the team at the near end and the end
    of the server, the score call (the server's score first), and the kind of pause before the point (a new game, a change
    of ends, a new set).
  - The winner evidence p (the chance that team A won) multiplies A by 2p and B by 2(1-p). With a typed score it is taken
    as calibrated. From the film alone the reader may be over-confident: the log odds are also tried times 0.6, 0.35 and
    0.15, and the evidence of the match weighs the four (`calibrate`).
    The team that serves wins a point with probability `ps` before any evidence.

The input is checked. A value that is no number from 0 to 1, a `server` that is not four such numbers with the sum 1, a time that
is no number, a `win_measured` that is no real True or False: each is a ValueError that names the point and the field. None is the
same as no key.

Rules of 40-40 ('adv', 'golden', 'star', the names of scripts/highlights/score_engine.py): two clear points, one
deciding point, or advantage two times and a deciding point at the third deuce. A set is first to 6 games, two
clear; at 6-6 a tie-break to 7 points, two clear.

The number of sets. From the film alone a film is a row of sets, up to `max_sets` (7), and it may stop at any point: no
rule says that the match is over at two sets, because friends play on. A typed score has 1 to 5 sets, and its last set may
be unfinished ("6-3 4-5"). A typed score of 1 to 3 finished sets keeps the old reading beside it (2 or 3 sets).

Output (decode()):
  - the most probable full sequence (Viterbi): for each detected point, false or real, the score before it, its set
    and game, its winner, and the real points that the film missed before it, with their winners (`rest_of_game`: from this
    point to the end of the game nothing was seen);
  - a point that is called false shows no score, so it is never `sure` and never `games_sure`, and a film without one point that
    shows a score passes no gate;
  - for each point `p_games`, the chance that its set and games score is right (the points of the game aside), and
    `games_sure`, true when that is at least `gate_games_point` (0.995 from the film alone, 0.99 with a typed score) and the point is
    not called false;
  - `games`: for each game of the sequence `set`, `game` (its number), `before` (the games before it), `first` and `last`
    (its first and last detected real point), `winner` (None when the film stops inside it), `p_winner` (the chance that
    this game was played at this score AND that this team won it) and `p_borders` (the chance that `first` and `last` are
    its true first and last detected points, at this score);
  - `games_expected`, the mean p_games of the points that show a score, and `gate.games_pass`, true when that is at least
    `gate_games_share` (0.99);
  - for each point `p_right`: the posterior chance (forward-backward) that its winner AND its score are right, or, for a
    point that is called false, that it is false; and `sure`, true from `gate_point` (0.995 from the film alone, 0.99
    with a typed score) when the point is not called false;
  - `win_measured`: at each point, whether its winner evidence was taken as measured, and at the top the number of such points;
  - `super_tb_p`: the chance that the third set is a tie-break to 10; `super_tiebreak` marks that game in `games`;
  - `expected_right`: the mean p_right, the expected share of points with the right winner and score;
  - `match_p`: the chance that every label of the sequence is right (strict: one wrong point of 200 fails it);
  - `end_skip`: the habit of the best reading;
  - the gate of the point score: `gate.pass` when expected_right is at least `gate_share` (0.99) and the final score (if
    given) and the evidence agree.
From the film alone every chance is the mean over all readings (40-40, trust in the winner evidence, habit, finder, third set),
weighed by their evidence; the sequence comes from the best one.

A typed final score is an anchor: the decoder takes only matches that end at that score, or a film that stops at a state
from which that score is still reachable. It also measures, by a Bayes factor against the prior, whether the evidence
agrees with that score (`anchor_agrees`). When it does not (below 0.5), the decoder does not force a fit: it returns the
free decode and two failed gates, and each chance is the smaller of the two readings (with the final score, and without
it), as either of the two can be the wrong one. Else each chance is the mix of the two, weighed by `anchor_agrees`.

Speed: numpy over the score states and the 16 configurations, with states of no weight dropped (`prune`). A match of
200 points takes about 4 seconds on one core from the film alone, and about one second with a final score.
"""
import copy, itertools, json, math, re, sys
import numpy as np

TEAMS = ('A', 'B')
PLAYERS = ('A1', 'A2', 'B1', 'B2')      # a player id is its index; its team is id // 2
WORD = ['0', '15', '30', '40']          # the words of a score call, as in scripts/highlights/score_log.py
VARIANTS = ('adv', 'golden', 'star')
NC = 16                                  # configurations of a set: t | pa << 1 | pb << 2 | e0 << 3

DEFAULTS = dict(
    pm=0.03,          # the chance that a real point is missing before a detected point (each one; at most max_missing)
    pf=0.03,          # the chance that a detected point is false
    finder=None,      # pairs (pm, pf): how good the point finder is on this film. Each is tried, and the evidence weighs them.
                      # None: FINDERS from the film alone when pm and pf are not given, else the one pair above
    p_lost=None,      # the chance, at each missed step, that the rest of a game is missing and not one point (the pause must be long
                      # then: `pause_lost`). None: 0.002 from the film alone when pm is not given, else 0
    super_tb=None,    # True: a third set can also be one tie-break to 10 points; the evidence chooses. None: from the film alone
    ps=0.6,           # the chance that the serving team wins a point, before the evidence
    pcont=0.8,        # the chance that the team that serves first in a set follows on from the last set
    p_end_skip=(0.02, 0.15, 0.4),  # the habit of the match: the chance that players skip a change of ends that is due. More
                      # than one value: each is tried, and the evidence weighs them. One number: that habit is a fact
    p_end_late=0.02,  # the chance that they change where no change is due (never more than p_end_skip)
    p_order=None,     # the chance, at the end of each game, that a team turns the order of its two servers (they serve out of
                      # turn). None: 0 with a typed score, 0.02 from the film alone, where one such game moved a whole set
    call_err=0.05,    # the chance that a heard score call is wrong
    call_vocab=18,    # the number of different calls a wrong call spreads over
    max_missing=2,    # at most this many missing real points before one detected point
    q_end=0.5,        # only in the free reading beside a typed score of 2 or 3 finished sets: the match ends after two sets
    tb_to=7,          # the points of a tie-break at 6-6
    max_sets=None,    # None: 7 from the film alone; 3 in the free reading beside a typed score of 2 or 3 finished sets
    temper=1.0,       # the winner evidence is used as logit(p) * temper (1.0: as it comes)
    calibrate=None,   # True: the trust in the winner evidence (temper) comes from the match itself. With a typed score the
                      # best of 1, 0.6 and 0.35; from the film alone 1, 0.6, 0.35 and 0.15, each weighed by its evidence.
                      # None: True from the film alone, False with a typed score
    anchor_right=0.99,  # the prior chance that the typed final score is right
    film_full=None,   # the prior chance that the film stops at the end of the match (else at any point). None: 0.8, and from
                      # the film alone 0.5 that it stops at the end of a set, as nothing says which set is the last
    gate_share=0.99,  # the match gate passes when the expected share of right points (the mean p_right) reaches this
    gate_point=0.99,  # a point is marked sure from this p_right. From the film alone FILM_SURE, when the caller gives no value
    gate_games_point=0.99,  # the game score of a point is marked sure (games_sure) from this p_games. The same
    gate_games_share=0.99,  # the gate of the game score passes when the mean p_games reaches this
    game_borders=True,  # False: p_borders of the games is left out (about a quarter faster)
    prune=None,       # states with less weight than this (after each step the weights sum to 1) are dropped. None: 1e-12, and
                      # from the film alone 1e-9 (no p_games moved by 0.0001 on 18 matches, a quarter faster)
    # pause before a point: lognormal (median seconds, sigma of the log) for each kind of gap
    pause_in_game=(20.0, 0.35), pause_new_game=(35.0, 0.35), pause_ends=(80.0, 0.35), pause_set=(150.0, 0.4),
    pause_skip=None,            # True: a change of ends that is skipped has the pause of a new game. None: from the film alone
    pause_gap=(50.0, 0.6),      # a gap that holds a missed point
    pause_false=(12.0, 0.8),    # before a false point
    pause_lost=(180.0, 0.6),    # a gap in which the rest of a game was played (only with p_lost)
    pause_broad=0.05,           # a broad part in every pause density (median 30 s, sigma 1.5): no pause is impossible
)

FINDERS = ((0.01, 0.01), (0.03, 0.03), (0.1, 0.1))
FILM_SURE = 0.995     # from the film alone a point needs more: a reader of the winner that is too sure of itself still gets some of its
                      # way, and at 0.99 such films gave less than 99% right (simulation, 25 December 2026)


# ---------------------------------------------------------------- the rules
def game_over(a, b, mode):
    """-> 0 (team A won the game), 1 (team B) or None, at a points to b."""
    if max(a, b) < 4: return None
    if abs(a - b) >= 2 or mode == 'golden' or (mode == 'star' and a + b == 11): return 0 if a > b else 1
    return None


def tb_over(a, b, to=7):
    if max(a, b) >= to and abs(a - b) >= 2: return 0 if a > b else 1
    return None


def game_key(st):
    """The game of a state: (set, games of A, games of B); a super tie-break is not the first game of a set, so it has a mark."""
    return st[:3] + st[3:4] if st[3:4] == ('s',) else st[:3]


def set_over(ga, gb):
    """-> 0 or 1 (the team that won the set) or None, at ga games to gb."""
    if (max(ga, gb) >= 6 and abs(ga - gb) >= 2) or max(ga, gb) == 7: return 0 if ga > gb else 1
    return None


def game_canon(a, b, mode):
    """With advantage only the difference matters from 3-3 on: 5-4 is 4-3 (the parity, so the side, stays)."""
    if mode == 'adv' and a >= 3 and b >= 3:
        d = a - b
        return 3 + max(d, 0), 3 + max(-d, 0)
    return a, b


def tb_canon(a, b):
    """A long tie-break: 18-18 is 6-6. 24 points less keep the server (every 8) and the ends (every 12)."""
    while min(a, b) >= 18: a, b = a - 12, b - 12
    return a, b


def valid_final(final):
    """-> list of (ga, gb) or raise: 1 to 5 sets, each a finished set; only the last one may be unfinished (4-5)."""
    out = [tuple(int(x) for x in s) for s in final]
    if not 1 <= len(out) <= 5: raise ValueError('a match has 1 to 5 sets')
    for i, s in enumerate(out):
        if min(s) < 0 or max(s) > 7 or (max(s) == 7 and min(s) < 5): raise ValueError(f'not a set score: {s}')
        if set_over(*s) is None and i < len(out) - 1: raise ValueError(f'only the last set may be unfinished: {s}')
    return out


def two_or_three_sets(final):
    """A typed score that fits the rule "the match is over at two sets" (or a friendly third set): 1 to 3 finished sets."""
    return bool(final) and len(final) <= 3 and set_over(*final[-1]) is not None


def parse_final(text):
    """'6-3 4-6 7-6' -> [(6, 3), (4, 6), (7, 6)]"""
    return valid_final([tuple(int(x) for x in s.split('-')) for s in text.replace(',', ' ').split()])


def call_label(srv, rcv, kind):
    """The words of a score call, the server's score first: '30-15', '40-40', 'AD-40'; in a tie-break '3-2'."""
    if kind != 'g': return f'{srv}-{rcv}'
    if srv >= 3 and rcv >= 3: return '40-40' if srv == rcv else ('AD-40' if srv > rcv else '40-AD')
    return f'{WORD[srv]}-{WORD[rcv]}'


def points_label(a, b, kind):
    """The points of a score from team A's side: '30-15', 'AD-40', or a tie-break count '5-4'."""
    return call_label(a, b, kind)


# ---------------------------------------------------------------- the state space
def config_tables():
    c = np.arange(NC)
    t, pa, pb, e0 = c & 1, (c >> 1) & 1, (c >> 2) & 1, (c >> 3) & 1
    srv = np.zeros((4, NC), int)                       # server of each place in the order, for each configuration
    for k in range(NC):
        fa, sa, fb, sb = pa[k], 1 - pa[k], 2 + pb[k], 2 + (1 - pb[k])
        srv[:, k] = [fa, fb, sa, sb] if t[k] == 0 else [fb, fa, sb, sa]
    return t, pa, pb, e0, srv


CT, CPA, CPB, CE0, SRV = config_tables()


class Space:
    """Every score a match can pass through (with a final score: only those from which it can still be reached), the
    point edges between them, and what each score says about the serve, for one rule at 40-40.

    open_: a row of sets with no rule that ends the match (from the film alone, or a typed score of 4 or 5 sets or with an
    unfinished last set). track: the configuration also holds which team was at the near end at the last detected point
    (32 configurations, so twice the work); only `ends_changed` needs it. super_: the third set is one tie-break to 10 points
    (a "super tie-break": the kind 's')."""

    def __init__(self, mode, final=None, P=None, open_=None, track=False, super_=False):
        P = dict(DEFAULTS, **(P or {}))
        assert mode in VARIANTS
        self.open = not two_or_three_sets(final) if open_ is None else open_
        self.mode, self.final, self.track, self.super = mode, final, track, super_
        P = self.P = self.fill(P)
        nc = self.nc = NC * 2 if track else NC
        base = np.arange(nc) % NC
        n_sets = len(final) if final else P['max_sets']
        states, index = [], {}

        def add(st):
            if st not in index: index[st] = len(states); states.append(st)
            return index[st]

        for si in range(n_sets):
            F = final[si] if final else None
            for ga in range(7):
                for gb in range(7):
                    if set_over(ga, gb) is not None: continue
                    if F and (ga > F[0] or gb > F[1]): continue
                    kind = 't' if (ga, gb) == (6, 6) else 'g'
                    if super_ and si == 2:
                        if ga + gb: continue
                        kind = 's'
                    to = 10 if kind == 's' else P['tb_to']
                    todo = [(0, 0)]; seen = {(0, 0)}
                    while todo:
                        a, b = todo.pop()
                        add((si, ga, gb, kind, a, b))
                        for w in (0, 1):
                            na, nb = a + (w == 0), b + (w == 1)
                            if kind == 'g':
                                if game_over(na, nb, mode) is not None: continue
                                nxt = game_canon(na, nb, mode)
                            else:
                                if tb_over(na, nb, to) is not None: continue
                                nxt = tb_canon(na, nb)
                            if nxt not in seen: seen.add(nxt); todo.append(nxt)
        self.OVER = len(states); states.append(('over',)); index[('over',)] = self.OVER
        self.states, self.index, self.n_sets = states, index, n_sets
        S = self.S = len(states)
        self.start = index[(0, 0, 0, 'g', 0, 0)]

        side = np.zeros(S, int); pos = np.zeros(S, int); fpar = np.zeros(S, int); pclass = np.zeros(S, int)
        labels = [[None, None] for _ in range(S)]
        src, wl, dst, fac, mix = [], [], [], [], []
        for i, st in enumerate(states[:-1]):
            si, ga, gb, kind, a, b = st
            k = a + b; g = ga + gb; big = kind == 's'; to = 10 if big else P['tb_to']
            if big: kind = 't'                              # the serve and the ends go as in a tie-break
            side[i] = k % 2
            if kind == 'g':
                pos[i] = g % 4; fpar[i] = ((g + 1) // 2) % 2
                if k == 0: pclass[i] = (1 if si == 0 else 3) if g == 0 else (2 if g % 2 == 1 else 1)
                else: pclass[i] = 0
            else:
                pos[i] = ((k + 1) // 2) % 4; fpar[i] = (6 + k // 6) % 2
                pclass[i] = (3 if big else 1) if k == 0 else (2 if k % 6 == 0 else 0)
            for team in (0, 1):
                labels[i][team] = call_label(a, b, kind) if team == 0 else call_label(b, a, kind)
            for w in (0, 1):
                na, nb = a + (w == 0), b + (w == 1)
                won = game_over(na, nb, mode) if kind == 'g' else tb_over(na, nb, to)
                if won is None:
                    nxt = game_canon(na, nb, mode) if kind == 'g' else tb_canon(na, nb)
                    em = 6 if kind == 't' and (na + nb) % 6 == 0 else -1
                    src.append(i); wl.append(w); dst.append(index[st[:4] + nxt]); fac.append(1.0); mix.append(em)
                    continue
                nga, ngb = ga + (won == 0), gb + (won == 1)
                em_g = 4 if (nga + ngb) % 2 else 5          # a change of ends is due after an odd game
                if (nga, ngb) == (6, 6):
                    key = (si, 6, 6, 't', 0, 0)
                    if key in index: src.append(i); wl.append(w); dst.append(index[key]); fac.append(1.0); mix.append(em_g)
                    continue
                if set_over(nga, ngb) is None and not big:
                    key = (si, nga, ngb, 'g', 0, 0)
                    if key in index: src.append(i); wl.append(w); dst.append(index[key]); fac.append(1.0); mix.append(em_g)
                    continue
                if final and (nga, ngb) != tuple(final[si]): continue
                G = nga + ngb
                changes = (G + 1) // 2 if kind == 'g' else 6 + (k + 1 - 1) // 6 + 1
                mtype = (G % 2) * 2 + changes % 2
                outs = []
                if si + 1 < n_sets:
                    nstart = index[(si + 1, 0, 0, 's' if super_ and si == 1 else 'g', 0, 0)]
                    if not final and si == 1 and not self.open: outs = [(nstart, 1 - P['q_end']), (self.OVER, P['q_end'])]
                    else: outs = [(nstart, 1.0)]
                else: outs = [(self.OVER, 1.0)]
                for d, f in outs: src.append(i); wl.append(w); dst.append(d); fac.append(f); mix.append(mtype)
        self.side, self.pos, self.fpar, self.pclass = side, pos, fpar, pclass
        gkeys = {}
        self.gid = np.array([gkeys.setdefault(game_key(st), len(gkeys)) for st in states])   # rows with the same set and games
        self.gkeys = gkeys
        self.labels = labels
        self.e_src, self.e_w, self.e_dst = np.array(src), np.array(wl), np.array(dst)
        self.e_fac, self.e_mix = np.array(fac), np.array(mix)
        self.out_edges = [[] for _ in range(S)]
        for j, s in enumerate(src): self.out_edges[s].append(j)

        # what the score and the configuration say about the serve
        self.SRVS = SRV[:, base][pos]                                   # (S, NC) the server's player id
        self.SRVS[self.OVER] = 0
        self.STEAM = self.SRVS // 2
        near_team = CE0[base][None, :] ^ fpar[:, None]
        self.NEAR = (near_team == self.STEAM)                  # the server stands at the near end
        self.NEAR_A = (near_team == 0)                         # team A stands at the near end
        vocab = {}
        for i in range(S - 1):
            for team in (0, 1): vocab.setdefault(labels[i][team], len(vocab))
        self.vocab = vocab
        cid = np.full((S, 2), -1)
        for i in range(S - 1): cid[i] = [vocab[labels[i][0]], vocab[labels[i][1]]]
        self.CALLS = np.take_along_axis(cid, self.STEAM, axis=1)    # (S, NC)
        ps = P['ps']
        pw = np.where(self.STEAM[:, None, :] == np.array([0, 1])[None, :, None], ps, 1 - ps)  # (S, 2, NC)
        self.PWE = pw[self.e_src, self.e_w, :] * self.e_fac[:, None]
        # The states with the same evidence are one class: the likelihood of a point is a small table (class, configuration).
        look = np.stack([pos, side, fpar, cid[:, 0], cid[:, 1], np.arange(S) == self.OVER], axis=1)
        _, self.rep, cls = np.unique(look, axis=0, return_index=True, return_inverse=True); self.cls = cls.reshape(-1)
        self.NEAR_A = self.NEAR_A[self.rep]                    # by class, as it is used most
        self.ar = np.arange(nc)
        self.flip = (base ^ 8) + (np.arange(nc) - base)        # the same configuration with the ends turned
        self.swap = [(base ^ b) + (np.arange(nc) - base) for b in (2, 4)]      # and with the servers of A, of B turned
        wide = max(map(len, self.out_edges)); self.edge_tab = np.full((S, wide), -1)      # the edges of each state, and where they lead
        for s, js in enumerate(self.out_edges): self.edge_tab[s, :len(js)] = js
        self.edge_dst = np.where(self.edge_tab >= 0, self.e_dst[self.edge_tab], S)
        self.ends_game = self.gid[self.e_src] != self.gid[self.e_dst]
        self.g_edges = np.flatnonzero(self.ends_game)
        # "lost" edges: the film misses the rest of a game. One for each game and winner, from any state of the game
        kinds = {(int(self.gid[src[j]]), wl[j], dst[j], mix[j]): fac[j] for j in self.g_edges}; n_w = {}
        for g, w, d, _ in kinds: n_w[g, w, d] = n_w.get((g, w, d), 0) + 1      # a tie-break can end after an odd or an even number of changes
        lost = sorted((k, p / 2 / n_w[k[:3]]) for k, p in kinds.items())
        self.l_gid, self.l_w, self.l_dst, self.l_mix = np.array([k for k, _ in lost], int).reshape(-1, 4).T; self.l_p = np.array([p for _, p in lost])
        self.lost_edges = [[] for _ in gkeys]
        for (g, *k), p in lost: self.lost_edges[g].append((*k, p))
        by = [np.flatnonzero(self.l_gid == g) for g in range(len(gkeys))]; wide = max(map(len, by))
        self.lost_tab = np.array([np.r_[x, np.full(wide - len(x), -1)] for x in by]).astype(int)
        self.lost_dst = np.where(self.lost_tab >= 0, self.l_dst[self.lost_tab], S)
        self._neutral, self._before = {}, {}
        if final and set_over(*final[-1]) is None:             # an unfinished last set: the match stops at any point of its last game
            stops = [i for i, st in enumerate(states[:-1]) if st[:3] == (n_sets - 1,) + tuple(final[-1])]
        elif self.open and not final: stops = [i for i, st in enumerate(states[:-1]) if st[0] > 0 and st[1:3] + st[4:] == (0, 0, 0, 0)] + [self.OVER]
        else: stops = [self.OVER]
        self.stops = np.array(stops)
        self.set_habit(P['p_end_skip'], P['p_end_late'], P['p_order'])

    def fill(self, P):
        """The parameters that depend on the kind of match, and one habit (the first) where more than one is given."""
        P = dict(P)
        if P['max_sets'] is None: P['max_sets'] = 7 if self.open else 3
        if P['film_full'] is None: P['film_full'] = 0.5 if self.open and not self.final else 0.8
        if P['p_lost'] is None: P['p_lost'] = 0.0
        if P['prune'] is None: P['prune'] = 1e-9 if self.open and not self.final else 1e-12
        if P['p_order'] is None: P['p_order'] = 0.02 if self.open and not self.final else 0.0
        if P['pause_skip'] is None: P['pause_skip'] = self.open and not self.final
        if isinstance(P['p_end_skip'], (tuple, list)): P['p_end_skip'] = P['p_end_skip'][0]
        return P

    def set_habit(self, skip, late, order=0.0):
        """The chance that a change of ends is skipped, the chance of one that is not due, and that of a turn of the servers."""
        late = min(skip, late); self.order = order
        M = mix_matrices(self.P['pcont'], skip, late, order)
        self.M = np.stack([np.kron(np.eye(2), m) for m in M]) if self.track else M
        pk = np.array([0.0, 0.0, 0.0, 0.0, skip, late, skip])        # by the kind of edge
        self.flips = pk

    # ------------------------------------------------------------ the near team at the last detected point (track)
    def settle(self, v, rows):
        """Weights at a detected point: the configuration takes the team that is at the near end now."""
        if not self.track: return v
        t = v[:, :NC] + v[:, NC:]; a = self.NEAR_A[self.cls[rows]][:, :NC]
        return np.concatenate([np.where(a, 0.0, t), np.where(a, t, 0.0)], axis=1)

    def unsettle(self, u, rows):
        """The backward move of settle(): the value of each configuration before it takes the near team of now."""
        if not self.track: return u
        x = np.where(self.NEAR_A[self.cls[rows]][:, :NC], u[:, NC:], u[:, :NC])
        return np.concatenate([x, x], axis=1)

    # ------------------------------------------------------------ moves of weight along point edges
    def turn(self, v, kind, p, best=False):
        """The end of a game (or 6 points of a tie-break): what the players do about the ends and the servers: three turns
        that do not depend on each other (as matrix 4 to 6 of mix_matrices). Each is symmetric, so weights and values move in
        the same way. best: the best move and not the sum."""
        p = p[:, None]
        v = np.maximum((1.0 - p) * v, p * v[:, self.flip]) if best else (1.0 - p) * v + p * v[:, self.flip]
        if self.order > 0:
            o = np.where(kind == 6, 0.0, self.order)[:, None]
            for f in self.swap: v = np.maximum((1.0 - o) * v, o * v[:, f]) if best else (1.0 - o) * v + o * v[:, f]
        return v

    def rows_at(self, *lists):
        """The rows of the lists, each one time, in order."""
        m = np.zeros(self.S, bool)
        for x in lists: m[x] = True
        return np.flatnonzero(m)

    def reach(self, rows, lost=False):
        """The rows that a point (lost: or the rest of a game) leads to from `rows`."""
        m = np.zeros(self.S + 1, bool); m[self.edge_dst[rows]] = True
        if lost: m[self.lost_dst[self.gid[rows]]] = True
        return np.flatnonzero(m[:-1])

    # ------------------------------------------------------------ the evidence of one detected point
    def pause_lik(self, pz):
        """The density of the pause for each kind of gap (`pclass` of a state). With `pause_skip` a change of ends that is due
        and skipped has the pause of an ordinary new game: players who do not walk do not wait (the habit weighs the two; the
        ends that are seen do not)."""
        P = self.P; g, n, c, s = (pause_density(pz, P[k], P) for k in ('pause_in_game', 'pause_new_game', 'pause_ends', 'pause_set'))
        if P['pause_skip']: h = P['p_end_skip']; c = (1 - h) * c + h * n
        return np.array([g, n, c, s])

    def lik(self, ob):
        """-> (e, f, pe, gap, pfl, evw, lost): the likelihood of the point's evidence if it is real (e, by the class `cls` of the
        state and the configuration) or false (f), of its pause (pe by the kind of gap, `pclass` of the state; gap after a
        missed point; pfl before a false point), of the winner evidence (evw for A and B), and the chance that
        the rest of a game is lost before it."""
        P = self.P
        e = np.ones((len(self.rep), self.nc))
        sv = ob.get('server')
        if sv is not None:
            pi = np.clip(np.asarray(sv, float), 1e-3, None); pi = pi / pi.sum()
            e *= (4 * pi)[self.SRVS[self.rep]]
        elif ob.get('server_team') is not None:
            q = min(max(float(ob['server_team']), 1e-3), 1 - 1e-3)
            e *= np.array([2 * q, 2 * (1 - q)])[self.STEAM[self.rep]]
        if ob.get('side') is not None:
            q = min(max(float(ob['side']), 1e-3), 1 - 1e-3)
            e *= np.where(self.side[self.rep] == 0, 2 * q, 2 * (1 - q))[:, None]
        if ob.get('near') is not None:
            q = min(max(float(ob['near']), 1e-3), 1 - 1e-3)
            e *= np.where(self.NEAR[self.rep], 2 * q, 2 * (1 - q))
        if ob.get('near_team') is not None:
            q = min(max(float(ob['near_team']), 1e-3), 1 - 1e-3)
            e *= np.where(self.NEAR_A, 2 * q, 2 * (1 - q))
        if self.track and ob.get('ends_changed') is not None:
            q = min(max(float(ob['ends_changed']), 1e-3), 1 - 1e-3)
            e *= np.where(self.NEAR_A != (np.arange(self.nc) >= NC), 2 * q, 2 * (1 - q))
        if ob.get('call') is not None and ob['call'] in self.vocab:
            V, er = P['call_vocab'], P['call_err']
            e *= np.where(self.CALLS[self.rep] == self.vocab[ob['call']], V * (1 - er), V * er / (V - 1))
        f = 0.5 * e + 0.5
        e[self.cls[self.OVER]] = 0.0; f[self.cls[self.OVER]] = 1.0
        if ob.get('real') is not None:            # a check of the point itself: the chance that it is a real point
            q = min(max(float(ob['real']), 1e-3), 1 - 1e-3); e *= 2 * q; f *= 2 * (1 - q)
        pz = ob.get('pause')
        if pz is None or pz <= 0:
            pe, gap, pfl, lost = np.ones(4), 1.0, 1.0, P['p_lost']
        else:
            d = lambda m: pause_density(pz, m, P)
            pe, gap, pfl = self.pause_lik(pz), d(P['pause_gap']), d(P['pause_false'])
            far = pause_density(pz, P['pause_lost'], dict(P, pause_broad=0.0)) / gap       # the path takes `gap` too
            lost = P['p_lost'] * far if far > 0.01 else 0.0              # nobody plays a game in 25 seconds
        return e, f, pe, gap, pfl, winner_weights(ob, P['temper']), lost

    # ------------------------------------------------------------ the passes
    def forward(self, obs, store=True, neutral=False, liks=None):
        """-> (log of the evidence, one Step for each point (with its weights, when `store`), the final (rows, weights))."""
        P = self.P; pf, K, prune = P['pf'], P['max_missing'], P['prune']
        act, a = np.array([self.start]), np.where(np.arange(self.nc) < NC, 1.0 / NC, 0.0)[None, :]
        logZ, steps = 0.0, []
        for n_, ob in enumerate(obs):
            e, f, pe, gap, pfl, evw, lost = self.lik({}) if neutral else liks[n_] if liks else self.lik(ob)
            st = Step(self, act, lost); n = st.n; al = st.out[:n]; c = self.cls[al]
            x = np.zeros((n, self.nc)); x[st.act] = a
            pre, cur, levels = np.zeros_like(x), x, []
            for lev in range(K):
                if lev and store: levels.append(cur)
                cur = st.miss(cur, lost); pre += cur
            r = self.settle((x * pe[self.pclass[al], None] + pre * gap) * e[c], al)
            new = (1 - pf) * st.play(r, evw); new[:n] += pf * self.settle((x + pre) * f[c] * pfl, al)
            s = new.sum()
            if not s > 0: return -math.inf, steps, None
            new /= s; logZ += math.log(s)
            if prune > 0: new[new < prune] = 0.0
            nxt = np.flatnonzero(new.any(axis=1))
            if store:
                st.a, st.pre, st.levels, st.scale, st.nxt = a, pre, levels, s, nxt
                st.close(); steps.append(st)
            act, a = st.out[nxt], new[nxt]
        tot = (a * self.endw(len(obs))[act, None]).sum()
        return (logZ + math.log(tot) if tot > 0 else -math.inf), steps, (act, a)

    def neutral_logz(self, n):
        """forward() with no evidence at all, for n points. By symmetry over (pa, pb, e0) only the 2 serving-team
        parities (t in {0, 1}) matter, so this runs on (S, 2) instead of (S, 16) and extends incrementally on demand."""
        P = self.P; pm, pf, K = P['pm'], P['pf'], P['max_missing']
        cache = self._neutral
        key = (pm, pf, P['film_full'], K, P['prune'])
        st = cache.get(key)
        if st is None:
            # configs c=0 (t=0) and c=1 (t=1) represent the two serving-team parities
            a = np.zeros((self.S, 2)); a[self.start] = 0.5
            act0 = np.array([self.start], np.int32)
            tot0 = (a[act0] * self.endw(0)[act0, None]).sum()
            st = dict(a=a, act0=act0, logZ=0.0, dead=False, curve=[math.log(tot0) if tot0 > 0 else -math.inf])
            cache[key] = st
        curve = st['curve']
        if len(curve) > n:
            return curve[n]

        pc = P['pcont']; M = np.array([[[pc, 1 - pc], [1 - pc, pc]], [[1 - pc, pc], [pc, 1 - pc]]])       # an even, an odd set

        def push2(v, act):
            e = self.edge_tab[act]; e = e[e >= 0]
            x = v[self.e_src[e]] * self.PWE[e, :2]; mix = self.e_mix[e]
            for k in range(4):
                ms = np.flatnonzero(mix == k)
                if len(ms): x[ms] = x[ms] @ M[k // 2]
            return np.bincount((self.e_dst[e][:, None] * 2 + np.arange(2)).ravel(), x.ravel(), minlength=self.S * 2).reshape(self.S, 2)

        a, act0, logZ, dead = st['a'], st['act0'], st['logZ'], st['dead']
        start_k = len(curve)
        # For free spaces (final=None) precompute a bit ahead; for match-specific finals compute only up to n
        target = max(n, 260) if self.final is None else n
        for k in range(start_k, target + 1):
            if dead:
                curve.append(-math.inf); continue
            pre1 = np.zeros((self.S, 2)); cur, cr, wgt = a, act0, 1.0
            supps = [act0]
            for _ in range(K):
                cur = push2(cur, cr); cr = np.flatnonzero(cur.any(axis=1)); wgt *= pm
                if len(cr): pre1[cr] += wgt * cur[cr]
                supps.append(cr)
            all_act = supps[0] if K == 0 else self.rows_at(*supps)
            r = np.zeros((self.S, 2))
            if len(all_act): r[all_act] = a[all_act] + pre1[all_act]
            new = (1 - pf) * push2(r, all_act)
            if len(all_act): new[all_act] += pf * r[all_act]
            s = new.sum()
            if not s > 0:
                dead = True; curve.append(-math.inf); continue
            new /= s; logZ += math.log(s); new[new < P['prune']] = 0.0
            a = new; act0 = np.flatnonzero(a.any(axis=1))
            tot = (a[act0] * self.endw(k)[act0, None]).sum() if len(act0) else 0.0
            curve.append(logZ + math.log(tot) if tot > 0 else -math.inf)
        st['a'], st['act0'], st['logZ'], st['dead'] = a, act0, logZ, dead
        return curve[n]

    def endw(self, n):
        """The weight of each state as the last one of the film: the end of the match (film_full; from the film alone: the end
        of any set), or a film that stops early, at any one of its n points."""
        w = np.full(self.S, (1 - self.P['film_full']) / max(n, 1)); w[self.stops] = self.P['film_full']
        return w

    def viterbi(self, obs, liks=None, alphas=None):
        """The most probable path: a backward pass of maxima, then a walk forward. -> one step for each detected point:
        dict(missing=[(row, winner, lost)], row=the score before it, kind='real'|'false', winner). lost: not one point, but the
        rest of the game is missing, and `winner` won that game. With evidence that no path allows, every point is false."""
        P = self.P; pm, pf, K = P['pm'], P['pf'], P['max_missing']; N = len(obs)
        liks = liks or [self.lik(o) for o in obs]
        if alphas is None or len(alphas) != N: _, alphas, end = self.forward(obs, liks=liks)
        if len(alphas) != N and P['prune'] > 0:                      # only weight that was dropped can explain it: drop nothing
            sp = copy.copy(self); sp.P = dict(P, prune=0.0); _, alphas, end = sp.forward(obs, liks=liks)
        if len(alphas) != N: return [dict(missing=[], row=self.start, kind='false', winner=None, after=self.start) for _ in obs]
        if not N: return []
        last = alphas[-1]; rows = last.out[last.nxt]; psi = np.repeat(self.endw(N)[rows, None], self.nc, axis=1)
        vals = [None] * N + [(rows, psi)]; after = [None] * N        # the values before each point; after 0, 1, ... missed steps
        for i in range(N - 1, -1, -1):
            e, f, pe, gap, pfl, evw, lost = liks[i]; st = alphas[i].open(); al = st.out[:st.n]; c = self.cls[al]
            u = np.zeros((len(st.out), self.nc)); u[st.nxt] = psi
            hr = (1 - pf) * e[c] * self.unsettle(st.back(u, evw, best=True), al)
            hf = pf * f[c] * pfl * self.unsettle(u[:st.n], al)
            best = np.maximum(pe[self.pclass[al], None] * hr, hf); m = np.maximum(gap * hr, hf); after[i] = [m]
            for _ in range(K):
                m = st.miss_back(m, lost); after[i].append(m); best = np.maximum(best, m)
            psi = best[st.act]; mx = psi.max()
            if mx > 0: psi = psi / mx
            vals[i] = (al[st.act], psi); st.close()
        at = lambda rv, r, c: float(rv[1][k[0], c]) if len(k := np.flatnonzero(rv[0] == r)) else 0.0
        row = self.start; c = int(np.argmax(psi[0])); steps = []

        def move(r, c, w, d, k, fac, nxt):
            """The best next place after one edge. -> (value, winner, row, configuration)."""
            if k < 0: return fac * at(nxt, d, c), w, d, c
            rv = np.flatnonzero(nxt[0] == d)
            if not len(rv): return 0.0, w, d, c
            vv = self.M[k][c] * nxt[1][rv[0]]; c2 = int(np.argmax(vv)); return fac * float(vv[c2]), w, d, c2
        for i in range(N):
            e, f, pe, gap, pfl, evw, lost = liks[i]; st = alphas[i]; al = st.out[:st.n]; nxt = vals[i + 1]; miss = []
            here = [at((al, x), row, c) for x in after[i][1:]]       # the best path with 1, 2, ... missed steps first

            def finish(r, c, pz):
                ec, fc = e[self.cls[r], c], f[self.cls[r], c]
                if self.track: c = c % NC + NC * int(self.NEAR_A[self.cls[r], c])
                res = [(pf * fc * pfl * at(nxt, r, c), None, r, c)]
                for j in self.out_edges[r]:
                    w = int(self.e_w[j]); res.append(move(r, c, w, int(self.e_dst[j]), self.e_mix[j], (1 - pf) * ec * pz * self.PWE[j, c] * (1.0 if evw is None else evw[w]), nxt))
                return max(res, key=lambda x: x[0])
            res = finish(row, c, pe[self.pclass[row]])
            if here and max(here) > res[0]:
                for left in range(int(np.argmax(here)), -1, -1):     # the missed steps, one by one
                    ops = [move(row, c, int(self.e_w[j]), int(self.e_dst[j]), self.e_mix[j], pm * self.PWE[j, c], (al, after[i][left])) + (False,) for j in self.out_edges[row]]
                    if lost > 0: ops += [move(row, c, w, d, k, lost * p, (al, after[i][left])) + (True,) for w, d, k, p in self.lost_edges[self.gid[row]]]
                    _, w, d, c2, whole = max(ops, key=lambda x: x[0])
                    miss.append((row, w, whole)); row, c = d, c2
                res = finish(row, c, gap)
            _, w, d, c = res
            steps.append(dict(missing=miss, row=row, kind='false' if w is None else 'real', winner=w, after=d)); row = d
        return steps

    def rows_of(self, steps):
        """Steps whose rows are state tuples -> the same steps with this space's rows (None: not in this space)."""
        ix = lambda t: self.index.get(t)
        return [dict(missing=[(ix(t), w, lost) for t, w, lost in st['missing']], row=ix(st['row']), kind=st['kind'],
                     winner=st['winner'], key=game_key(st['row'])) for st in steps]

    def tuples_of(self, steps):
        T = self.states
        return [dict(missing=[(T[r], w, lost) for r, w, lost in st['missing']], row=T[st['row']], kind=st['kind'],
                     winner=st['winner'], after=T[st['after']]) for st in steps]

    def posteriors(self, obs, alphas, steps, liks=None, detail=None):
        """A backward pass of sums. -> for each step (p_right, p_winner, p_score, p_false, p_games): the chance that
        the step's winner and score are both right, that its winner is right, that its score is right, that the point
        is false, that its set and games (the points of the game aside) are right.
        For a step that the sequence calls false, all five are the chance that it is false.
        detail: a dict that takes `won` (the chance that each game, by gid, was played and won by A, by B) and `beta`
        (the backward values before each step, for borders())."""
        P = self.P; pm, pf, K = P['pm'], P['pf'], P['max_missing']
        N = len(obs); out = [None] * N
        if not N: return out
        rows = alphas[-1].out[alphas[-1].nxt]; b = np.repeat(self.endw(N)[rows, None], self.nc, axis=1)
        if detail is not None: won = detail['won'] = np.zeros((len(self.gkeys), 2)); detail['beta'] = [None] * N + [b]
        for i in range(N - 1, -1, -1):
            e, f, pe, gap, pfl, evw, lost = liks[i] if liks else self.lik(obs[i])
            s = alphas[i].open(); n = s.n; al = s.out[:n]; c = self.cls[al]; ep = pe[self.pclass[al], None]; e_s, f_s = e[c], f[c]
            u = np.zeros((len(s.out), self.nc)); u[s.nxt] = b
            x = np.zeros((n, self.nc)); x[s.act] = s.a
            ev = evw if evw is not None else np.ones(2)
            v = s.values(u)                                          # for each edge: the value after it, times its prior
            R = s.by_winner(v) * ev[:, None, None]
            RA_s, RB_s, b_s = (self.unsettle(y, al) for y in (R[0], R[1], u[:n]))
            r_s = (x * ep + s.pre * gap) * e_s; fl_s = (x + s.pre) * f_s * pfl
            numA_s = (1 - pf) * r_s * RA_s; numB_s = (1 - pf) * r_s * RB_s
            sA, sB, sF = numA_s.sum(), numB_s.sum(), pf * (fl_s * b_s).sum(); tot = sA + sB + sF
            st = steps[i]; row = st['row']
            if tot <= 0: out[i] = (0.0, 0.0, 0.0, 0.0, 0.0)
            elif st['kind'] == 'false': out[i] = (sF / tot,) * 5
            else:
                nw_s, sw = (numA_s, sA) if st['winner'] == 0 else (numB_s, sB)
                same = self.gid[al] == self.gkeys.get(st['key'], -1); one = al == (-1 if row is None else row)
                pg_v = (numA_s[same].sum() + numB_s[same].sum()) / tot
                out[i] = (nw_s[one].sum() / tot, sw / tot, (numA_s[one].sum() + numB_s[one].sum()) / tot, sF / tot, pg_v)
            hr_s = (1 - pf) * e_s * (RA_s + RB_s); hf_s = pf * f_s * pfl * b_s
            bn = ep * hr_s + hf_s; m = gap * hr_s + hf_s; mixed = []
            for _ in range(K):                             # `mixed`: for each edge, the value after a missed step along it
                y = s.values(np.concatenate([m, np.zeros((len(s.out) - n, self.nc))]), lost=lost); mixed.append(y)
                m = s.gather(y); bn += m
            if detail is not None and tot > 0:
                self.game_ends(won, s, self.settle((1 - pf) / tot * r_s, al), v, ev)
                for t in range(K):                         # a game that ends with missed point t + 1 before this detection
                    self.game_ends(won, s, (x if t == 0 else s.levels[t - 1]) / tot, sum(mixed[:K - t]), (1.0, 1.0), missed=True)
            b = bn[s.act]; mx = b.max()
            if mx > 0: b = b / mx
            if detail is not None: detail['beta'][i] = b
            s.close()
        return out

    def game_ends(self, won, s, x, v, ev, missed=False):
        """Add to won[gid, winner] the weight of the edges of step `s` that end a game, from the weights x (v: the value of
        each edge)."""
        j = s.ends; w = self.e_w[s.e[j]]
        np.add.at(won, (self.gid[s.out[s.src[j]]], w), (x[s.src[j]] * v[j]).sum(axis=1) * np.asarray(ev)[w])
        if missed and s.nl: np.add.at(won, (self.l_gid[s.le], self.l_w[s.le]), (s.by_game(x)[s.lg] * v[len(s.e):]).sum(axis=1))

    def borders(self, alphas, end, beta, liks, gid, first, last, window=3):
        """The chance that `first` and `last` are the first and the last detected real point of the game `gid`: a forward
        pass over the stretch of the game in which a real point has this game there and no other game does. Before and after
        the stretch, `window` points are held to "not this game" (a real point of the game further away has no chance).
        end: the final weights of forward()"""
        P = self.P; pf, K = P['pf'], P['max_missing']; N = len(alphas)
        i0, i1 = max(0, first - window), min(N, last + 1 + window)
        near = self.before_game(gid)[self.gid[alphas[i0].out[alphas[i0].act]]]        # only what can still reach the game
        c = np.where(near[:, None], alphas[i0].a, 0.0)
        for i in range(i0, i1):
            e, f, pe, gap, pfl, evw, lost = liks[i]; s = alphas[i].open(); n = s.n; al = s.out[:n]; k = self.cls[al]
            if not c.any(): s.close(); return 0.0
            x = np.zeros((n, self.nc)); x[s.act] = c; pre, cur = np.zeros_like(x), x
            for _ in range(K): cur = s.miss(cur, lost); pre += cur
            here = self.gid[al] == gid
            r = (x * pe[self.pclass[al], None] + pre * gap) * e[k]
            if i in (first, last): r[~here] = 0.0
            elif i < first or i > last: r[here] = 0.0
            new = (1 - pf) * s.play(self.settle(r, al), evw)
            if i not in (first, last): new[:n] += pf * self.settle((x + pre) * f[k] * pfl, al)
            c = new[s.nxt] / s.scale; s.close()
        num = (c * beta[i1]).sum(); den = ((end[1] if i1 == N else alphas[i1].a) * beta[i1]).sum()
        return float(min(1.0, num / den)) if den > 0 else 0.0

    def before_game(self, gid):
        """-> for each gid: is it the game itself, or one of the games that can come to it (one or two before it; three when
        whole games may be missing)?"""
        key = (gid, self.P['p_lost'] > 0)
        if key not in self._before:
            to = np.zeros(len(self.gkeys), bool); to[gid] = True
            gs, gd = self.gid[self.e_src[self.g_edges]], self.gid[self.e_dst[self.g_edges]]
            for _ in range(3 if self.P['p_lost'] > 0 else 2): to[gs[to[gd]]] = True
            self._before[key] = to
        return self._before[key]

    def path_logp(self, obs, steps, liks=None):
        """The log weight of every path with the labels of `steps` (scores, missing points, false points, winners),
        summed over the configurations. exp(path_logp - forward logZ) = the chance that all labels are right."""
        P = self.P; pm, pf = P['pm'], P['pf']
        cur = {self.start: np.where(np.arange(self.nc) < NC, 1.0 / NC, 0.0)}; logp = 0.0
        settle = lambda v, r: self.settle(v[None, :], np.array([r]))[0]

        def move(cur, r, w, fac, whole=False):
            v = cur.get(r); nxt = {}
            if v is None or r is None: return nxt
            for w2, d, k, p in ([x for x in self.lost_edges[self.gid[r]]] if whole else [(int(self.e_w[j]), int(self.e_dst[j]), self.e_mix[j], self.PWE[j]) for j in self.out_edges[r]]):
                if w2 != w: continue
                vv = v * p * fac
                if k >= 0: vv = vv @ self.M[k]
                nxt[d] = nxt[d] + vv if d in nxt else vv
            return nxt
        for i, st in enumerate(steps):
            e, f, pe, gap, pfl, evw, lost = liks[i] if liks else self.lik(obs[i])
            for r, w, whole in st['missing']: cur = move(cur, r, w, lost if whole else pm, whole)
            r = st['row']
            if r is None or r not in cur: return -math.inf
            v = cur[r]; c = self.cls[r]
            if st['kind'] == 'false': cur = {r: settle(v * pf * f[c] * pfl, r)}
            else:
                w = st['winner']; pz = gap if st['missing'] else pe[self.pclass[r]]
                cur = move({r: settle(v * (1 - pf) * e[c] * pz * (1.0 if evw is None else evw[w]), r)}, r, w, 1.0)
            s = sum(v.sum() for v in cur.values())
            if s <= 0: return -math.inf
            logp += math.log(s); cur = {k: v / s for k, v in cur.items()}
        ew = self.endw(len(steps)); s = sum(v.sum() * ew[k] for k, v in cur.items())
        return logp + math.log(s) if s > 0 else -math.inf


class Step:
    """One detected point in a pass, on the few rows that have weight there (`act`) and what these can come to.

    out: these rows: first the `n` rows at which the point itself can be (up to max_missing missed steps from `act`), then
    the others that a point leads to from there. act: the places in `out` of the rows with weight. e, src, dst, kind: the
    edges from the n rows, with places in `out`; behind them the "lost" edges (the rest of a game is missing), one for each
    game and winner, which start from the sum of the rows of their game."""
    __slots__ = ('sp', 'out', 'n', 'act', 'e', 'src', 'dst', 'kind', 'nl', 'le', 'lg', 'ng', 'sub', 'subg', 'ends', 'turns', 'sets', 'PW',
                 'f_dst', 'f_src', 'a', 'pre', 'levels', 'scale', 'nxt')

    def __init__(self, sp, act, lost):
        self.sp = sp; K = sp.P['max_missing']; lost = K > 0 and lost > 0; levels = [act]
        for _ in range(K): levels.append(sp.reach(levels[-1], lost))
        al = sp.rows_at(*levels); m = np.ones(sp.S, bool); m[al] = False; more = sp.reach(al)
        self.out = out = np.concatenate([al, more[m[more]]]); self.n = len(al)
        loc = np.empty(sp.S, np.int64); loc[out] = np.arange(len(out))
        self.act = loc[act]
        e = sp.edge_tab[al]; self.e = e = e[e >= 0]; self.src, dst, kind = loc[sp.e_src[e]], sp.e_dst[e], sp.e_mix[e]; self.nl = 0
        if lost:
            sub = sp.rows_at(*levels[:-1]); g = np.zeros(len(sp.gkeys), bool); g[sp.gid[sub]] = True; g = np.flatnonzero(g)
            gl = np.empty(len(sp.gkeys), np.int64); gl[g] = np.arange(len(g))
            le = sp.lost_tab[g]; self.le = le = le[le >= 0]; self.nl, self.ng = len(le), len(g)
            self.lg, self.sub, self.subg = gl[sp.l_gid[le]], loc[sub], gl[sp.gid[sub]]
            dst, kind = np.concatenate([dst, sp.l_dst[le]]), np.concatenate([kind, sp.l_mix[le]])
        self.dst, self.kind = loc[dst], kind
        self.ends = np.flatnonzero(sp.ends_game[e])
        self.turns = np.flatnonzero(kind >= 4); self.sets = [(k, np.flatnonzero(kind == k)) for k in range(4) if (kind == k).any()]
        self.PW = self.f_dst = self.f_src = None; self.open()

    def open(self):
        """What can be made again at once is not kept in memory between the passes."""
        if self.PW is None:
            nc, ar = self.sp.nc, self.sp.ar
            self.PW = self.sp.PWE[self.e]; self.f_dst = (self.dst[:, None] * nc + ar).ravel(); self.f_src = (self.src[:, None] * nc + ar).ravel()
        return self

    def close(self): self.PW = self.f_dst = self.f_src = None

    def mix(self, v, back=False, best=False):
        """What the players do at the end of a game or a set, for weights (forward) or values (back) by edge, in place."""
        sp = self.sp; t = self.turns if len(v) == len(self.kind) else self.turns[self.turns < len(v)]
        if len(t): k = self.kind[t]; v[t] = sp.turn(v[t], k, sp.flips[k], best)
        for k, ms in self.sets:
            if len(v) != len(self.kind): ms = ms[ms < len(v)]
            if not len(ms): continue
            if best: v[ms] = (v[ms][:, None, :] * sp.M[k][None, :, :]).max(axis=2)
            else: v[ms] = v[ms] @ (sp.M[k].T if back else sp.M[k])
        return v

    def total(self, flat, v, n):
        nc = self.sp.nc; return np.bincount(flat[:v.size], v.ravel(), minlength=n * nc).reshape(n, nc)

    def by_game(self, x):
        """The sum of the weights x of the rows of each game."""
        nc = self.sp.nc; return np.bincount((self.subg[:, None] * nc + self.sp.ar).ravel(), x[self.sub].ravel(), minlength=self.ng * nc).reshape(self.ng, nc)

    def play(self, r, evw):
        """The weights after the detected point, on `out`: each winner by the prior and the evidence."""
        v = r[self.src] * self.PW
        if evw is not None: v *= evw[self.sp.e_w[self.e]][:, None]
        return self.total(self.f_dst, self.mix(v), len(self.out))

    def miss(self, x, lost):
        """The weights after one missed step from x: a missed point, or the rest of the game."""
        sp = self.sp; v = x[self.src] * self.PW * sp.P['pm']
        if self.nl: v = np.concatenate([v, self.by_game(x)[self.lg] * (lost * sp.l_p[self.le])[:, None]])
        return self.total(self.f_dst, self.mix(v), len(self.out))[:self.n]

    def values(self, u, lost=None, best=False):
        """For each edge the value after it (u, on `out`) times its prior. lost: for the edges of a missed step, the chance of a
        lost game."""
        ne = len(self.e); missed = lost is not None; v = self.mix(u[self.dst if missed else self.dst[:ne]], back=True, best=best)
        v[:ne] *= self.PW * self.sp.P['pm'] if missed else self.PW
        if missed and self.nl: v[ne:] *= (lost * self.sp.l_p[self.le])[:, None]
        return v

    def by_winner(self, v):
        """The sum of the edge values of each row, for each winner."""
        nc = self.sp.nc; w = self.sp.e_w[self.e]
        return np.bincount(self.f_src + np.repeat(w * self.n * nc, nc), v.ravel(), minlength=2 * self.n * nc).reshape(2, self.n, nc)

    def top(self, v):
        """The best edge value of each row (the edges are in the order of the rows)."""
        out = np.zeros((self.n, self.sp.nc)); ne = len(self.e)
        if ne: at = np.flatnonzero(np.r_[True, self.src[1:] != self.src[:-1]]); out[self.src[at]] = np.maximum.reduceat(v[:ne], at, axis=0)
        return out

    def back(self, u, evw, best):
        v = self.values(u, best=best)
        if evw is not None: v *= evw[self.sp.e_w[self.e]][:, None]
        return self.top(v)

    def gather(self, v, best=False):
        """The value of each row from the values of the edges of a missed step."""
        ne = len(self.e); out = self.top(v) if best else self.total(self.f_src, v[:ne], self.n)
        if self.nl:
            g = np.zeros((self.ng, self.sp.nc)); (np.maximum if best else np.add).at(g, self.lg, v[ne:]); g = g[self.subg]
            out[self.sub] = np.maximum(out[self.sub], g) if best else out[self.sub] + g
        return out

    def miss_back(self, m, lost):
        return self.gather(self.values(np.concatenate([m, np.zeros((len(self.out) - self.n, self.sp.nc))]), lost, True), True)


def winner_weights(ob, temper):
    if ob.get('win') is None: return None
    p = min(max(float(ob['win']), 1e-4), 1 - 1e-4)
    if temper != 1.0 and not ob.get('win_measured'): p = 1 / (1 + math.exp(-temper * math.log(p / (1 - p))))
    return np.array([2 * p, 2 * (1 - p)])


def pause_density(x, m, P):
    med, sg = m
    lx = math.log(x)
    core = math.exp(-0.5 * ((lx - math.log(med)) / sg) ** 2) / (x * sg * math.sqrt(2 * math.pi))
    broad = math.exp(-0.5 * ((lx - math.log(30.0)) / 1.5) ** 2) / (x * 1.5 * math.sqrt(2 * math.pi))
    return (1 - P['pause_broad']) * core + P['pause_broad'] * broad


def mix_matrices(pcont, skip=0.0, late=None, order=0.0):
    """The configuration of the next set from the configuration of the last one (0..3: odd games, odd changes), plus 4 to 6
    inside a set (e0 flips when the players do not do what is due): the end of a game when a change of ends is due (after an
    odd number of games; skipped with chance `skip`), when none is due (taken with chance `late`), and 6 points of a
    tie-break (due). At the end of a game each team also turns the order of its two servers with chance `order`."""
    late = skip if late is None else late
    M = np.zeros((7, NC, NC))
    for gpar in (0, 1):
        for fpar in (0, 1):
            k = gpar * 2 + fpar; flip = skip if gpar else late
            for c in range(NC):
                for c2 in range(NC):
                    pe = (1 - flip) if CE0[c2] == (CE0[c] ^ fpar) else flip
                    if pe == 0.0: continue
                    pt = pcont if CT[c2] == (CT[c] ^ gpar) else 1 - pcont
                    M[k, c, c2] = pt * pe * 0.25
    for k, flip, o in ((4, skip, order), (5, late, order), (6, skip, 0.0)):
        for c in range(NC):
            for x in range(8):                              # x: bit 0 turns the servers of A, bit 1 those of B, bit 2 the ends
                pr = (flip if x & 4 else 1 - flip) * (o if x & 1 else 1 - o) * (o if x & 2 else 1 - o)
                if pr > 0: M[k, c, c ^ (x << 1)] = pr
    return M


# ---------------------------------------------------------------- the decoder
_SPACES = {}


def get_space(mode, final, P, open_=None, track=False, super_=False):
    P = dict(DEFAULTS, **P)
    if open_ is None: open_ = not two_or_three_sets(final)
    key = (mode, tuple(final) if final else None, open_, track, super_, P['ps'], P['pcont'], P['q_end'], P['tb_to'], P['max_sets'])
    base = _SPACES.get(key)
    if base is None:
        if len(_SPACES) > 1200: _SPACES.clear()
        base = _SPACES[key] = Space(mode, final, P, open_, track, super_)
        base.by_habit = {}
    P = base.fill(P); habit = (P['p_end_skip'], P['p_end_late'], P['p_order'])
    if habit not in base.by_habit:                       # the same states and edges, with another habit
        sp = base.by_habit[habit] = copy.copy(base); sp.set_habit(*habit)
    sp = copy.copy(base.by_habit[habit])                 # the caller's own: its parameters do not change under another run
    sp.P = P                     # the parameters that do not change the states (pm, pf, the evidence) come from here
    return sp


# ---------------------------------------------------------------- the input
def number(x):
    return isinstance(x, (int, float, np.integer, np.floating)) and not isinstance(x, bool) and math.isfinite(x)


def check_points(points):
    """Raise ValueError, with the point and the field, for evidence that is not what decode() says. None is the same as no key.
    Nothing is repaired and nothing is dropped: a reader that sends rubbish is broken, and its other numbers are not safe."""
    def bad(i, key, v, want): raise ValueError(f'point {i}: {key} is {v!r}, and it must be {want}')
    for i, ob in enumerate(points):
        if not isinstance(ob, dict): raise ValueError(f'point {i} is {ob!r}, and it must be a dict')
        for key in ('server_team', 'side', 'near', 'near_team', 'ends_changed', 'win', 'real'):
            v = ob.get(key)
            if v is not None and not (number(v) and 0 <= v <= 1): bad(i, key, v, 'a number from 0 to 1')
        v = ob.get('server')
        if v is not None:
            if not isinstance(v, (list, tuple, np.ndarray)) or len(v) != 4 or not all(number(x) and 0 <= x <= 1 for x in v) or abs(sum(v) - 1) > 0.02:
                bad(i, 'server', v, 'four numbers from 0 to 1 (A1, A2, B1, B2) with the sum 1')
        for key in ('start', 'end', 'pause'):
            v = ob.get(key)
            if v is not None and not (number(v) and (key != 'pause' or v >= 0)): bad(i, key, v, 'a number of seconds')
        if ob.get('win_measured') is not None and not isinstance(ob['win_measured'], (bool, np.bool_)): bad(i, 'win_measured', ob['win_measured'], 'True or False')
        if ob.get('call') is not None and not (isinstance(ob['call'], str) and CALL.fullmatch(ob['call'])): bad(i, 'call', ob['call'], "a score like '30-15', 'AD-40' or '3-2'")


CALL = re.compile(r'(\d{1,2}|AD)-(\d{1,2}|AD)')


def prepare(points):
    """The pause before each point from the times, where no pause is given."""
    obs, prev_end = [], None
    for p in points:
        ob = dict(p)
        if ob.get('pause') is None and prev_end is not None and ob.get('start') is not None:
            ob['pause'] = float(ob['start']) - float(prev_end)
        if ob.get('end') is not None: prev_end = ob['end']
        obs.append(ob)
    return obs


def score_of(st):
    """A state tuple -> the score as the app shows it."""
    if st[0] == 'over': return dict(over=True)
    si, ga, gb, kind, a, b = st
    return dict(set=si + 1, games=[ga, gb], game=ga + gb + 1, tiebreak=kind != 'g', points=points_label(a, b, kind))


def log_mean(x):
    """The log of the mean of exp(x)."""
    x = np.asarray(x, float); top = x.max()
    return float(top + math.log(np.exp(x - top).mean())) if math.isfinite(top) else -math.inf


def shares(x):
    """Log weights -> weights that sum to 1 (all the same when none is possible)."""
    x = np.asarray(x, float)
    if not math.isfinite(x.max()): return np.full(len(x), 1.0 / len(x))
    w = np.exp(x - x.max())
    return w / w.sum()


def passes(obs, r):
    """The stored forward pass of a run (one at a time is in memory)."""
    if r['alphas'] is None: _, r['alphas'], r['end'] = r['sp'].forward(obs, liks=r['liks'])
    return r['alphas']


def read(obs, final, modes, tempers, P, open_, track):
    """The forward pass for each reading of the match: the rule at 40-40, the trust in the winner evidence, the habit, how good
    the point finder is, and what the third set is. -> (list of dicts, the log of the evidence of every combination). With many
    combinations it changes one thing at a time from a middle one, adds the differences up, and leaves out what then has less
    than 0.3% of the weight (its evidence stays that estimate)."""
    habits = tuple(P['p_end_skip']) if isinstance(P['p_end_skip'], (tuple, list)) else (P['p_end_skip'],)
    finders = tuple(P.get('finder') or ((P['pm'], P['pf']),)); supers = (False, True) if P.get('super_tb') and len(obs) > 20 else (False,)
    liks, runs = {}, {}

    def run(k):
        if k not in runs:
            m, t, h, fd, big = k
            sp = get_space(m, final, dict(P, temper=t, p_end_skip=h, pm=fd[0], pf=fd[1]), open_, track, big)
            if (m, big) not in liks: liks[m, big] = [sp.lik(o) for o in obs]
            redo = sp.P['pause_skip'] and len(habits) > 1      # only the pause depends on the habit
            lk = [x[:2] + (sp.pause_lik(o['pause']) if redo and (o.get('pause') or 0) > 0 else x[2],) + x[3:5] + (winner_weights(o, t), x[6])
                  for x, o in zip(liks[m, big], obs)]
            z, _, end = sp.forward(obs, liks=lk, store=False)
            # the weights of 0, 1, ... missed steps before a point are 1, pm, ...: with more than one pm they must sum to 1
            fair = len(obs) * math.log(sum((fd[0] + sp.P['p_lost']) ** j for j in range(P['max_missing'] + 1))) if len(finders) > 1 else 0.0
            runs[k] = dict(mode=m, temper=t, habit=h, finder=fd, super=big, sp=sp, liks=lk, fair=fair, lz=z - fair, alphas=None, end=end)
        return runs[k]
    lz = lambda *k: run(k)['lz']
    every = list(itertools.product(modes, tempers, habits, finders, supers)); est = {}
    if len(every) > 4 and len(habits) > 1:
        t0, h0, f0 = tempers[0], habits[len(habits) // 2], finders[len(finders) // 2]
        m1 = max(modes, key=lambda m: lz(m, t0, h0, f0, False)); t1 = max(tempers, key=lambda t: lz(m1, t, h0, f0, False))
        h1 = max(habits, key=lambda h: lz(m1, t1, h, f0, False)); f1 = max(finders, key=lambda f: lz(m1, t1, h1, f, False))
        a, b = run((m1, t1, h1, f1, False)), run((m1, t1, h1, f1, supers[-1]))
        if len(supers) > 1 and abs(a['lz'] - b['lz']) < 1e-3 and max(third_set(a), third_set(b)) < 1e-3:
            every = [k for k in every if not k[4]]          # the film does not come to a third set: both kinds say the same
        base = lz(m1, t0, h0, f0, False), lz(m1, t1, h0, f0, False), lz(m1, t1, h1, f0, False), a['lz']
        if all(map(math.isfinite, base)):                    # the differences need every middle one
            for m, t, h, f, big in every:
                est[m, t, h, f, big] = (lz(m, t0, h0, f0, False) + lz(m1, t, h0, f0, False) - base[0] + lz(m1, t1, h, f0, False) - base[1]
                                        + lz(m1, t1, h1, f, False) - base[2] + (b['lz'] - base[3] if big else 0.0))
            w = dict(zip(every, shares([est[k] for k in every])))
            est.update({k: lz(*k) for k in every if w[k] > 0.003 or k in runs})
    if not est: est = {k: lz(*k) for k in every}
    return [runs[k] for k in every if k in runs], est


def third_set(r):
    """The weight of the paths of a run that are inside the third set (or after it) when the film stops."""
    if r['end'] is None: return 0.0
    rows, a = r['end']; T = r['sp'].states
    return float(sum(a[i].sum() for i, j in enumerate(rows) if T[j][0] == 'over' or T[j][0] > 2 or T[j][0] == 2 and any(T[j][1:3] + T[j][4:])))


def confidence(obs, runs, steps_t, games, borders=True):
    """What the runs (weighed by their evidence) say about the labels of the sequence and of its games.
    -> (N x 5 as Space.posteriors, the chance that all labels are right, for each game (p_winner, p_borders))."""
    N = len(obs); w = shares([r['lz'] for r in runs]); w[w < 1e-3] = 0.0; w = w / w.sum()
    order = np.argsort(-w); before = np.empty(len(w)); before[order] = np.cumsum(w[order]) - w[order]
    heavy = before < 0.998                                 # p_borders takes the most work: the last 0.2% of the weight counts as "wrong"
    conf, mp, gp = np.zeros((N, 5)), 0.0, np.zeros((len(games), 2))
    for k, (r, wt) in enumerate(zip(runs, w)):
        if wt == 0.0 or not math.isfinite(r['lz']) or len(passes(obs, r)) != N: continue
        sp, steps, d = r['sp'], r['sp'].rows_of(steps_t), {}
        conf += wt * np.array(sp.posteriors(obs, r['alphas'], steps, r['liks'], d)).reshape(N, 5)
        lp = sp.path_logp(obs, steps, r['liks'])
        mp += wt * (math.exp(lp - r['lz'] - r['fair']) if lp > -math.inf else 0.0)
        for i, g in enumerate(games):
            gid = sp.gkeys.get(g['id'])
            if gid is None: continue
            if g['winner'] is not None: gp[i, 0] += wt * min(1.0, d['won'][gid, g['winner']])
            if borders and g['first'] is not None and heavy[k]: gp[i, 1] += wt * sp.borders(r['alphas'], r['end'], d['beta'], r['liks'], gid, g['first'], g['last'])
        r['alphas'] = None                                 # used: free the memory
    return conf, mp, gp


def games_of(steps_t):
    """The games of the decoded sequence: key (set, games of A, games of B before it), first and last detected real point
    (None: the film missed the whole game), winner (0, 1, or None when the film stops inside it)."""
    out = []

    def at(st, w, i):
        if not out or out[-1]['key'] != st[:3]: out.append(dict(key=st[:3], id=game_key(st), first=None, last=None, winner=None, tie=st[3] != 'g', super=st[3] == 's'))
        g = out[-1]; g['won'] = w
        if i is not None: g['first'] = i if g['first'] is None else g['first']; g['last'] = i
    for i, st in enumerate(steps_t):
        for t, w, _ in st['missing']: at(t, w, None)
        if st['kind'] == 'real': at(st['row'], st['winner'], i)
    after = end_state(steps_t)
    for i, g in enumerate(out):
        w = g.pop('won')
        if i + 1 < len(out) or after[0] == 'over' or after[:3] != g['key']: g['winner'] = w
    return out


def decode(points, final=None, variant=None, params=None):
    """points: one dict for each detected point, every key optional:
         start, end (seconds), server (4 chances, players A1 A2 B1 B2) or server_team (the chance that A serves),
         side (the chance of a serve from the right), near (the chance that the SERVER stands at the near end),
         near_team (the chance that TEAM A is at the near end; it needs no server),
         ends_changed (the chance that the teams changed ends since the last detected point; 0.5 says nothing. Give it
         only for a change that near_team does not already tell: the two count as two witnesses),
         win (the chance that team A won), win_measured (True: this `win` comes from a reader that was measured on labelled
         points, so the trust that the match gives to the other winner evidence does not touch it), call (a heard score, the server's score first: '30-15', 'AD-40', '3-2'),
         pause (seconds before the point; else from start and the last end),
         real (the chance that the detection is a real point, from a check of the point itself).
       final: the set scores from the app, e.g. [(6, 3), (4, 6), (7, 6)] or '6-3 4-6 7-6', 1 to 5 sets, the last one may be
         unfinished; or None (the film alone).
       variant: 'adv', 'golden', 'star', or None ('adv' or 'golden' by the evidence; from the film alone both, weighed).
       -> dict (see the top of this file)."""
    given = params or {}; P = dict(DEFAULTS, **given); check_points(points)
    if isinstance(final, str): final = parse_final(final)
    final = valid_final(final) if final else None
    open_ = not two_or_three_sets(final)
    if final:                   # one model for the reading with the typed score and for the free one beside it
        P['p_order'] = P['p_order'] or 0.0; P['pause_skip'] = bool(P['pause_skip']); P['p_lost'] = P['p_lost'] or 0.0
    else:
        for k in ('gate_point', 'gate_games_point'): P[k] = given.get(k, FILM_SURE)
        if P['finder'] is None and not ('pm' in given or 'pf' in given): P['finder'] = FINDERS
        if P['p_lost'] is None: P['p_lost'] = 0.0 if 'pm' in given else 0.002
        if P['super_tb'] is None: P['super_tb'] = True
    obs = prepare(points)
    if obs: obs[0].pop('ends_changed', None)
    track = any(o.get('ends_changed') is not None for o in obs)
    modes = [variant] if variant else ['adv', 'golden']
    calibrate = not final if P['calibrate'] is None else P['calibrate']
    tempers = [1.0, 0.6, 0.35] + ([] if final else [0.15]) if calibrate else [P['temper']]
    if not any(o.get('win') is not None and not o.get('win_measured') for o in obs): tempers = tempers[:1]      # nothing to trust or to doubt
    runs, est = read(obs, final, modes, tempers, P, open_, track)
    lzs = {}
    for (m, t, *_), z in est.items(): lzs.setdefault((m, t), []).append(z)
    lzs = {k: log_mean(v) for k, v in lzs.items()}
    if final:
        mode, temper = max(lzs, key=lzs.get); lz = lzs[(mode, temper)]
        pv = shares([lzs[(m, temper)] for m in modes])
        runs = [r for r in runs if (r['mode'], r['temper']) == (mode, temper)]
    else:                       # every reading that the evidence allows counts; the sequence comes from the best one
        by_mode = [log_mean([lzs[(m, t)] for t in tempers]) for m in modes]
        pv = shares(by_mode); lz = log_mean(by_mode); mode = modes[int(np.argmax(pv))]
        temper = max((r for r in runs if r['mode'] == mode), key=lambda r: r['lz'])['temper']
    res = dict(variant=mode, variant_p={m: float(x) for m, x in zip(modes, pv)}, temper=temper, log_evidence=lz)

    agree, conflict = 1.0, False
    if final:
        free, ef = read(obs, None, [mode], [temper], P, open_, track); lzf = log_mean(list(ef.values()))
        n_a = runs[0]['sp'].neutral_logz(len(obs)); n_f = free[0]['sp'].neutral_logz(len(obs))
        rho = P['anchor_right']
        if not math.isfinite(lz) or not math.isfinite(n_a):
            log_bf, bf, agree = -math.inf, 0.0, 0.0
        elif not math.isfinite(lzf) or not math.isfinite(n_f):
            log_bf, bf, agree = math.inf, math.inf, 1.0
        else:
            log_bf = (lz - n_a) - (lzf - n_f)
            bf = math.exp(min(500.0, max(-500.0, log_bf)))
            logit = min(500.0, max(-500.0, math.log((1 - rho) / rho) - log_bf))
            agree = 1.0 / (1.0 + math.exp(logit))
        conflict = agree < 0.5
        res.update(anchor_agrees=agree, anchor_conflict=conflict, anchor_bayes_factor=bf)
        if conflict and len(modes) > 1 and not math.isfinite(lz):
            # if final made every mode impossible, choose the mode from the free space
            fruns = {m: read(obs, None, [m], [temper], P, open_, track) for m in modes}
            flz = [log_mean(list(fruns[m][1].values())) for m in modes]
            pv = shares(flz); mode = modes[int(np.argmax(flz))]; free, lzf = fruns[mode][0], max(flz)
            res.update(variant=mode, variant_p={m: float(x) for m, x in zip(modes, pv)})
        use = free if conflict else runs
        readings = [(runs, lz, agree), (free, lzf, 1 - agree)]
    else:
        use = [r for r in runs if r['mode'] == mode]; w = shares([r['lz'] for r in runs])
        res['super_tb_p'] = float(sum(x for x, r in zip(w, runs) if r['super']))
        kind = [log_mean([r['lz'] for r in use if r['super'] == k] or [-math.inf]) + math.log(max(1, sum(r['super'] == k for r in use))) for k in (False, True)]
        use = [r for r in use if r['super'] == (kind[1] > kind[0])]
        readings = [(runs, lz, 1.0)]
    best = max(use, key=lambda r: r['lz'])
    steps_t = best['sp'].tuples_of(best['sp'].viterbi(obs, best['liks'], passes(obs, best)))
    games = games_of(steps_t)
    res['end_skip'] = best['habit']; res['finder'] = best['finder']

    N = len(obs); parts = []
    for rs, l, wt in readings:
        if (wt <= 1e-4 and not conflict) or not math.isfinite(l): parts.append((np.zeros((N, 5)), 0.0, np.zeros((len(games), 2))))
        else: parts.append(confidence(obs, rs, steps_t, games, P['game_borders']))
    if conflict:
        # the final score and the evidence disagree, and either can be the wrong one: a point is only as sure as
        # the less sure of the two readings (with the final score, and without it)
        conf, mp, gp = (np.minimum(a, b) for a, b in zip(*parts))
    else:
        conf, mp, gp = (sum(wt * x[k] for (_, _, wt), x in zip(readings, parts)) for k in range(3))
    mp = min(float(mp), 1.0)
    out = []
    for i, st in enumerate(steps_t):
        row = dict(i=i, false=st['kind'] == 'false',
                   missing_before=[dict(score=score_of(t), winner=TEAMS[w], rest_of_game=lost) for t, w, lost in st['missing']],
                   score=score_of(st['row']), state=st['row'], missing_states=[(t, w) for t, w, _ in st['missing']],
                   winner=None if st['winner'] is None else TEAMS[st['winner']],
                   p_right=float(conf[i, 0]), p_winner=float(conf[i, 1]), p_score=float(conf[i, 2]), p_false=float(conf[i, 3]),
                   p_games=float(conf[i, 4]), win_measured=bool(obs[i].get('win_measured')))
        row['sure'] = bool(not row['false'] and row['p_right'] >= P['gate_point'])
        row['games_sure'] = bool(not row['false'] and row['p_games'] >= P['gate_games_point'])
        out.append(row)
    res['points'] = out
    res['games'] = [dict(set=g['key'][0] + 1, game=g['key'][1] + g['key'][2] + 1, before=list(g['key'][1:]), key=g['key'], super_tiebreak=g['super'],
                         tiebreak=g['tie'], first=g['first'], last=g['last'], winner=None if g['winner'] is None else TEAMS[g['winner']],
                         p_winner=float(gp[i, 0]) if g['winner'] is not None else None,
                         p_borders=float(gp[i, 1]) if g['first'] is not None and P['game_borders'] else None) for i, g in enumerate(games)]
    res['match_p'] = mp; res['win_measured'] = sum(p['win_measured'] for p in out)
    shown = [i for i, p in enumerate(out) if not p['false']]          # a point that is called false shows no score: nothing to be sure of
    res['expected_right'] = float(conf[:, 0].mean()) if shown else 0.0
    res['games_expected'] = float(conf[shown, 4].mean()) if shown else 0.0
    res['gate'] = {'pass': bool(res['expected_right'] >= P['gate_share'] and not conflict),
                   'share_needed': P['gate_share'], 'point_p_needed': P['gate_point'],
                   'games_pass': bool(res['games_expected'] >= P['gate_games_share'] and not conflict),
                   'games_share_needed': P['gate_games_share'], 'games_point_p_needed': P['gate_games_point']}
    res['end_state'] = end_state(steps_t)
    return res


def end_state(steps_t):
    """The score after the last detected point of the decoded sequence (a state tuple)."""
    if not steps_t: return (0, 0, 0, 'g', 0, 0)
    return steps_t[-1].get('after')


if __name__ == '__main__':
    if len(sys.argv) < 2: sys.exit(__doc__.split('\n\n')[0] + '\n' + __doc__.split('\n\n')[1])
    pts = json.load(open(sys.argv[1])); pts = pts.get('points', pts) if isinstance(pts, dict) else pts
    var = next((a for a in sys.argv[2:] if a in VARIANTS), None); fin = [a for a in sys.argv[2:] if a not in VARIANTS]
    if len(fin) > 1: sys.exit(f'one final score, please: {fin}')
    r = decode(pts, fin[0] if fin else None, var)
    for p in r['points']:
        s = p['score']
        if p['false']: print(f"{p['i']:4d}  false point                     p={p['p_right']:.3f}"); continue
        for m in p['missing_before']: print(f"      missed {'the rest of the game from' if m['rest_of_game'] else 'point at'} set {m['score'].get('set')} {m['score'].get('games')} {m['score'].get('points')}, won by {m['winner']}")
        print(f"{p['i']:4d}  set {s['set']} games {s['games'][0]}-{s['games'][1]} points {s['points']:>6s}  won by {p['winner']}  p={p['p_right']:.3f}{'  sure' if p['sure'] else ''}")
    for g in r['games']:
        print(f"set {g['set']} game {g['game']} at {g['before'][0]}-{g['before'][1]}: points {g['first']} to {g['last']}, " + ('goes on when the film stops' if g['winner'] is None
              else f"won by {g['winner']} p={g['p_winner']:.3f}") + ('' if g['p_borders'] is None else f", borders p={g['p_borders']:.3f}"))
    print(f"game score: expected share right {r['games_expected']:.3f}, sure at {sum(p['games_sure'] for p in r['points'])} of {len(r['points'])} points, gate {'pass' if r['gate']['games_pass'] else 'fail'}")
    print(f"rule at 40-40: {r['variant']} {r['variant_p']}; match_p {r['match_p']:.3f}; gate {'pass' if r['gate']['pass'] else 'fail'}"
          + (f"; final score agrees {r['anchor_agrees']:.3f}" if 'anchor_agrees' in r else ''))
