"""The running score of a padel match from weak evidence for each point, held together by the rules of the game.

usage: decode.py <points.json> [final, e.g. "6-3 4-6 7-6"] [adv|golden|star]      (prints the decoded score)
       or import it: decode.decode(points, final=None, variant=None)

The rules are an error-correcting code. Who serves, from which side, from which end of the court, when the server
changes and when the ends change: each of these follows from the score alone. A point list that breaks them is not
a possible match. This file finds the most probable match that the evidence allows.

The model (a hidden Markov model; one step for each detected point):
  - The hidden state before a point is the score (set, games, points of the game or the tie-break) and the
    configuration of the set: the team that serves first, the first server of each team, and the team at the near
    end at the start of the set (16 configurations). The configuration is fixed inside a set except that players may
    skip a change of ends or take it late at any game or 6-point tie-break boundary (probability `p_end_skip`), so
    the change of ends is treated as evidence rather than a hard rule. At a new set the team that serves first
    follows on from the last set with probability `pcont`, the order inside each team is free, and ends follow the
    rule with probability `1 - p_end_skip`.
  - Before each detected point, 0, 1 or 2 real points may be missing (probability `pm` each). A detected point is
    false (a warm-up feed, a let, a second serve taken for a new point) with probability `pf`; a false point does
    not change the score.
  - From the state follow: the server (player and team), the serve side (right on the first point of a game, then
    each point the other side; in a tie-break the same by the count of its points), the end of the court of the
    server, the score call (the server's score first), and the kind of pause before the point (a new game, a change
    of ends, a new set).
  - The winner evidence p (the chance that team A won) is taken as calibrated: it multiplies A by 2p and B by 2(1-p).
    The team that serves wins a point with probability `ps` before any evidence.

Rules of 40-40 ('adv', 'golden', 'star', the names of scripts/highlights/score_engine.py): two clear points, one
deciding point, or advantage two times and a deciding point at the third deuce. A set is first to 6 games, two
clear; at 6-6 a tie-break to 7 points, two clear. A match has 2 or 3 sets (a third set after 2-0 is allowed).

Output (decode()):
  - the most probable full sequence (Viterbi): for each detected point, false or real, the score before it, its set
    and game, its winner, and the real points that the film missed before it, with their winners;
  - for each point `p_right`: the posterior chance (forward-backward) that its winner AND its score are right. With a
    final score it is the mix of the two readings, with and without the final score, weighed by `anchor_agrees`;
  - `p_games`: the chance that the set and games score of the point are right (the points of the game aside);
  - `expected_right`: the mean p_right, the expected share of points with the right winner and score;
  - `match_p`: the chance that every label of the sequence is right (strict: one wrong point of 200 fails it);
  - the match gate: `gate.pass` when expected_right is at least `gate_share` (0.99) and the final score and the
    evidence agree. The app shows the running score when the gate passes, and only the set scores when it fails.
The final set scores from the app are an anchor: the decoder takes only matches that end at that score, or a film
that stops at a state from which that score is still reachable. It also measures, by a Bayes factor against the
prior, whether the evidence agrees with that score (`anchor_agrees`). When it does not (below 0.5), the decoder
does not force a fit: it returns the free decode and a failed gate, and each p_right is the smaller of the two
readings (with the final score, and without it), as either of the two can be the wrong one.
A film is taken to run to the end of the match with chance `film_full` (0.8); else it stops at any point.

Speed: numpy over the score states and the 16 configurations, with states of no weight dropped (`prune`). A match of
200 points takes about one second on a laptop with a final score and the rule at 40-40 unknown (less when known).
"""
import json, math, sys
import numpy as np

TEAMS = ('A', 'B')
PLAYERS = ('A1', 'A2', 'B1', 'B2')      # a player id is its index; its team is id // 2
WORD = ['0', '15', '30', '40']          # the words of a score call, as in scripts/highlights/score_log.py
VARIANTS = ('adv', 'golden', 'star')
NC = 16                                  # configurations of a set: t | pa << 1 | pb << 2 | e0 << 3

DEFAULTS = dict(
    pm=0.03,          # the chance that a real point is missing before a detected point (each one; at most max_missing)
    pf=0.03,          # the chance that a detected point is false
    ps=0.6,           # the chance that the serving team wins a point, before the evidence
    pcont=0.8,        # the chance that the team that serves first in a set follows on from the last set
    p_end_skip=0.02,  # the chance that players skip a change of ends (or take it late) at a game or set boundary
    call_err=0.05,    # the chance that a heard score call is wrong
    call_vocab=18,    # the number of different calls a wrong call spreads over
    max_missing=2,    # at most this many missing real points before one detected point
    q_end=0.5,        # with no final score: the chance that the match ends after two sets
    tb_to=7,          # the points of a tie-break at 6-6
    max_sets=3,
    temper=1.0,       # the winner evidence is used as logit(p) * temper (1.0: as it comes)
    calibrate=False,  # True: choose temper from (1, 0.6, 0.35) by the evidence of the match itself
    anchor_right=0.99,  # the prior chance that the typed final score is right
    film_full=0.8,    # the prior chance that the film runs to the end of the match (else it stops at any point)
    gate_share=0.99,  # the match gate passes when the expected share of right points (the mean p_right) reaches this
    gate_point=0.99,  # a point is marked sure from this p_right
    prune=1e-12,      # states with less weight than this (after each step the weights sum to 1) are dropped
    # pause before a point: lognormal (median seconds, sigma of the log) for each kind of gap
    pause_in_game=(20.0, 0.35), pause_new_game=(35.0, 0.35), pause_ends=(80.0, 0.35), pause_set=(150.0, 0.4),
    pause_gap=(50.0, 0.6),      # a gap that holds a missed point
    pause_false=(12.0, 0.8),    # before a false point
    pause_broad=0.05,           # a broad part in every pause density (median 30 s, sigma 1.5): no pause is impossible
)


# ---------------------------------------------------------------- the rules
def game_over(a, b, mode):
    """-> 0 (team A won the game), 1 (team B) or None, at a points to b."""
    if max(a, b) < 4: return None
    if abs(a - b) >= 2 or mode == 'golden' or (mode == 'star' and a + b == 11): return 0 if a > b else 1
    return None


def tb_over(a, b, to=7):
    if max(a, b) >= to and abs(a - b) >= 2: return 0 if a > b else 1
    return None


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
    """-> list of (ga, gb) or raise: each set must be a finished set; the match 2 or 3 sets."""
    out = [tuple(int(x) for x in s) for s in final]
    if not 1 <= len(out) <= 3: raise ValueError('a match has 1 to 3 sets')
    for s in out:
        if set_over(*s) is None or max(s) > 7 or (max(s) == 7 and min(s) < 5): raise ValueError(f'not a set score: {s}')
    return out


def parse_final(text):
    """'6-3 4-6 7-6' -> [(6, 3), (4, 6), (7, 6)]"""
    return valid_final([tuple(int(x) for x in s.split('-')) for s in text.replace(',', ' ').split()])


def call_label(srv, rcv, kind):
    """The words of a score call, the server's score first: '30-15', '40-40', 'AD-40'; in a tie-break '3-2'."""
    if kind == 't': return f'{srv}-{rcv}'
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
FLIP_E0 = np.arange(NC) ^ 8


class Space:
    """Every score a match can pass through (with a final score: only those from which it can still be reached), the
    point edges between them, and what each score says about the serve, for one rule at 40-40."""

    def __init__(self, mode, final=None, P=None):
        P = dict(DEFAULTS, **(P or {}))
        assert mode in VARIANTS
        self.mode, self.final, self.P = mode, final, P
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
                                if tb_over(na, nb, P['tb_to']) is not None: continue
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
            k = a + b; g = ga + gb
            side[i] = k % 2
            if kind == 'g':
                pos[i] = g % 4; fpar[i] = ((g + 1) // 2) % 2
                if k == 0: pclass[i] = (-1 if si == 0 else 3) if g == 0 else (2 if g % 2 == 1 else 1)
                else: pclass[i] = 0
            else:
                pos[i] = ((k + 1) // 2) % 4; fpar[i] = (6 + k // 6) % 2
                pclass[i] = 1 if k == 0 else (2 if k % 6 == 0 else 0)
            for team in (0, 1):
                labels[i][team] = call_label(a, b, kind) if team == 0 else call_label(b, a, kind)
            for w in (0, 1):
                na, nb = a + (w == 0), b + (w == 1)
                won = game_over(na, nb, mode) if kind == 'g' else tb_over(na, nb, P['tb_to'])
                if won is None:
                    nxt = game_canon(na, nb, mode) if kind == 'g' else tb_canon(na, nb)
                    em = 4 if (kind == 't' and (na + nb) % 6 == 0 and P['p_end_skip'] > 0) else -1
                    src.append(i); wl.append(w); dst.append(index[(si, ga, gb, kind) + nxt]); fac.append(1.0); mix.append(em)
                    continue
                nga, ngb = ga + (won == 0), gb + (won == 1)
                em_g = 4 if P['p_end_skip'] > 0 else -1
                if (nga, ngb) == (6, 6):
                    key = (si, 6, 6, 't', 0, 0)
                    if key in index: src.append(i); wl.append(w); dst.append(index[key]); fac.append(1.0); mix.append(em_g)
                    continue
                if set_over(nga, ngb) is None:
                    key = (si, nga, ngb, 'g', 0, 0)
                    if key in index: src.append(i); wl.append(w); dst.append(index[key]); fac.append(1.0); mix.append(em_g)
                    continue
                if final and (nga, ngb) != tuple(final[si]): continue
                G = nga + ngb
                changes = (G + 1) // 2 if kind == 'g' else 6 + (k + 1 - 1) // 6 + 1
                mtype = (G % 2) * 2 + changes % 2
                outs = []
                if si + 1 < n_sets:
                    nstart = index[(si + 1, 0, 0, 'g', 0, 0)]
                    if not final and si == 1: outs = [(nstart, 1 - P['q_end']), (self.OVER, P['q_end'])]
                    else: outs = [(nstart, 1.0)]
                else: outs = [(self.OVER, 1.0)]
                for d, f in outs: src.append(i); wl.append(w); dst.append(d); fac.append(f); mix.append(mtype)
        self.side, self.pos, self.fpar, self.pclass = side, pos, fpar, pclass
        gkeys = {}
        self.gid = np.array([gkeys.setdefault(st[:3], len(gkeys)) for st in states])   # rows with the same set and games
        self.labels = labels
        self.e_src, self.e_w, self.e_dst = np.array(src), np.array(wl), np.array(dst)
        self.e_fac, self.e_mix = np.array(fac), np.array(mix)
        self.out_edges = [[] for _ in range(S)]
        for j, s in enumerate(src): self.out_edges[s].append(j)

        # what the score and the configuration say about the serve
        self.SRVS = SRV[pos]                                   # (S, NC) the server's player id
        self.SRVS[self.OVER] = 0
        self.STEAM = self.SRVS // 2
        self.NEAR = ((CE0[None, :] ^ fpar[:, None]) == self.STEAM)   # the server stands at the near end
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
        self.p_end_skip = P['p_end_skip']
        self.M = mix_matrices(P['pcont'], P['p_end_skip'])
        # Split edges into fast primary arrays (w=0, w=1, non-set-end) and the few set-end edges (mix in 0..3)
        self.d0 = np.full(S, -1, np.int32); self.d1 = np.full(S, -1, np.int32)
        self.has0 = np.zeros(S, bool); self.has1 = np.zeros(S, bool)
        self.flip0 = np.zeros(S, bool); self.flip1 = np.zeros(S, bool)
        self.pwe0 = np.zeros((S, NC)); self.pwe1 = np.zeros((S, NC))
        ssrc, sw, sdst, spwe, smix = [], [], [], [], []
        for j in range(len(src)):
            s, w, d, m = src[j], wl[j], dst[j], mix[j]
            if m in (-1, 4):
                if w == 0:
                    self.d0[s] = d; self.has0[s] = True; self.flip0[s] = (m == 4); self.pwe0[s] = self.PWE[j]
                else:
                    self.d1[s] = d; self.has1[s] = True; self.flip1[s] = (m == 4); self.pwe1[s] = self.PWE[j]
            else:
                ssrc.append(s); sw.append(w); sdst.append(d); spwe.append(self.PWE[j]); smix.append(m)
        self.set_src = np.array(ssrc, np.int32)
        self.set_w = np.array(sw, np.int32)
        self.set_dst = np.array(sdst, np.int32)
        self.set_pwe = np.array(spwe, float).reshape(-1, NC) if spwe else np.zeros((0, NC))
        self.set_mix = np.array(smix, np.int32)
        self.has_set = np.zeros(S, bool)
        if len(ssrc): self.has_set[self.set_src] = True
        self.set_by_src = {}
        for j, s in enumerate(ssrc): self.set_by_src.setdefault(int(s), []).append(j)
        self.all_non_over = np.arange(S - 1, dtype=np.int32)
        self.ar = np.arange(NC, dtype=np.int32)

    # ------------------------------------------------------------ moves of weight along point edges
    def _act(self, rows):
        if rows is None: return self.all_non_over
        if rows.dtype == np.bool_: return np.flatnonzero(rows)
        return rows

    def _set_sel(self, act, rows):
        if not len(self.set_src): return None
        if rows is None: return np.arange(len(self.set_src))
        if not self.has_set[act].any(): return None
        sel = []
        for s in act[self.has_set[act]]: sel.extend(self.set_by_src[int(s)])
        return np.array(sel, np.int32)

    def push(self, v, evw=None, rows=None):
        """Weight before a point -> weight after it (each winner by the prior and the evidence evw)."""
        act = self._act(rows)
        if len(act) == 0: return np.zeros((self.S, NC))
        pes = self.p_end_skip
        ew0 = 1.0 if evw is None else evw[0]
        ew1 = 1.0 if evw is None else evw[1]
        dsts, vals_l = [], []
        if ew0 != 0.0:
            a0 = act[self.has0[act]]
            if len(a0):
                val = v[a0] * (self.pwe0[a0] * ew0)
                if pes > 0:
                    fl = self.flip0[a0]
                    if fl.any():
                        vf = val[fl]; val[fl] = (1.0 - pes) * vf + pes * vf[:, FLIP_E0]
                dsts.append(self.d0[a0]); vals_l.append(val)
        if ew1 != 0.0:
            a1 = act[self.has1[act]]
            if len(a1):
                val = v[a1] * (self.pwe1[a1] * ew1)
                if pes > 0:
                    fl = self.flip1[a1]
                    if fl.any():
                        vf = val[fl]; val[fl] = (1.0 - pes) * vf + pes * vf[:, FLIP_E0]
                dsts.append(self.d1[a1]); vals_l.append(val)
        sel = self._set_sel(act, rows)
        if sel is not None:
            vals = v[self.set_src[sel]] * self.set_pwe[sel]
            if evw is not None: vals *= evw[self.set_w[sel]][:, None]
            mixv = self.set_mix[sel]
            for k in range(4):
                ms = np.flatnonzero(mixv == k)
                if len(ms): vals[ms] = vals[ms] @ self.M[k]
            dsts.append(self.set_dst[sel]); vals_l.append(vals)
        if not dsts: return np.zeros((self.S, NC))
        all_d = dsts[0] if len(dsts) == 1 else np.concatenate(dsts)
        all_v = vals_l[0] if len(vals_l) == 1 else np.concatenate(vals_l, axis=0)
        flat = (all_d[:, None] * NC + self.ar).ravel()
        return np.bincount(flat, all_v.ravel(), minlength=self.S * NC).reshape(self.S, NC)

    def pull(self, u, evw=None, rows=None):
        """The backward move: the value of each state before a point from the values after it."""
        act = self._act(rows)
        out = np.zeros((self.S, NC))
        if len(act) == 0: return out
        pes = self.p_end_skip
        ew0 = 1.0 if evw is None else evw[0]
        ew1 = 1.0 if evw is None else evw[1]
        if ew0 != 0.0:
            a0 = act[self.has0[act]]
            if len(a0):
                val = u[self.d0[a0]]
                if pes > 0:
                    fl = self.flip0[a0]
                    if fl.any():
                        val = val.copy()
                        vf = val[fl]; val[fl] = (1.0 - pes) * vf + pes * vf[:, FLIP_E0]
                out[a0] = val * (self.pwe0[a0] * ew0)
        if ew1 != 0.0:
            a1 = act[self.has1[act]]
            if len(a1):
                val = u[self.d1[a1]]
                if pes > 0:
                    fl = self.flip1[a1]
                    if fl.any():
                        val = val.copy()
                        vf = val[fl]; val[fl] = (1.0 - pes) * vf + pes * vf[:, FLIP_E0]
                out[a1] += val * (self.pwe1[a1] * ew1)
        sel = self._set_sel(act, rows)
        if sel is not None:
            vals = u[self.set_dst[sel]].copy()
            mixv = self.set_mix[sel]
            for k in range(4):
                ms = np.flatnonzero(mixv == k)
                if len(ms): vals[ms] = vals[ms] @ self.M[k].T
            vals *= self.set_pwe[sel]
            if evw is not None: vals *= evw[self.set_w[sel]][:, None]
            np.add.at(out, self.set_src[sel], vals)
        return out

    def pullmax(self, u, evw=None, rows=None):
        act = self._act(rows)
        out = np.zeros((self.S, NC))
        if len(act) == 0: return out
        pes = self.p_end_skip
        ew0 = 1.0 if evw is None else evw[0]
        ew1 = 1.0 if evw is None else evw[1]
        if ew0 != 0.0:
            a0 = act[self.has0[act]]
            if len(a0):
                val = u[self.d0[a0]]
                if pes > 0:
                    fl = self.flip0[a0]
                    if fl.any():
                        val = val.copy()
                        vf = val[fl]; val[fl] = np.maximum((1.0 - pes) * vf, pes * vf[:, FLIP_E0])
                out[a0] = val * (self.pwe0[a0] * ew0)
        if ew1 != 0.0:
            a1 = act[self.has1[act]]
            if len(a1):
                val = u[self.d1[a1]]
                if pes > 0:
                    fl = self.flip1[a1]
                    if fl.any():
                        val = val.copy()
                        vf = val[fl]; val[fl] = np.maximum((1.0 - pes) * vf, pes * vf[:, FLIP_E0])
                v1 = val * (self.pwe1[a1] * ew1)
                out[a1] = np.maximum(out[a1], v1)
        sel = self._set_sel(act, rows)
        if sel is not None:
            vals = np.empty((len(sel), NC))
            dst_u = u[self.set_dst[sel]]
            mixv = self.set_mix[sel]
            for k in range(4):
                ms = np.flatnonzero(mixv == k)
                if len(ms): vals[ms] = (dst_u[ms][:, None, :] * self.M[k][None, :, :]).max(axis=2)
            vals *= self.set_pwe[sel]
            if evw is not None: vals *= evw[self.set_w[sel]][:, None]
            np.maximum.at(out, self.set_src[sel], vals)
        return out

    # ------------------------------------------------------------ the evidence of one detected point
    def lik(self, ob):
        """-> (e, f, pe, gap, pfl, evw): the likelihood of the point's evidence if it is real (e, by state and
        configuration) or false (f), of its pause (pe by state; gap after a missed point; pfl before a false point),
        and of the winner evidence (evw for A and B)."""
        P = self.P
        e = np.ones((self.S, NC))
        sv = ob.get('server')
        if sv is not None:
            pi = np.clip(np.asarray(sv, float), 1e-3, None); pi = pi / pi.sum()
            e *= (4 * pi)[self.SRVS]
        elif ob.get('server_team') is not None:
            q = ob['server_team']; q = float(q[0]) if isinstance(q, (list, tuple)) else float(q)
            q = min(max(q, 1e-3), 1 - 1e-3)
            e *= np.array([2 * q, 2 * (1 - q)])[self.STEAM]
        if ob.get('side') is not None:
            q = min(max(float(ob['side']), 1e-3), 1 - 1e-3)
            e *= np.where(self.side == 0, 2 * q, 2 * (1 - q))[:, None]
        if ob.get('near') is not None:
            q = min(max(float(ob['near']), 1e-3), 1 - 1e-3)
            e *= np.where(self.NEAR, 2 * q, 2 * (1 - q))
        if ob.get('call') is not None and ob['call'] in self.vocab:
            V, er = P['call_vocab'], P['call_err']
            e *= np.where(self.CALLS == self.vocab[ob['call']], V * (1 - er), V * er / (V - 1))
        f = 0.5 * e + 0.5
        e[self.OVER] = 0.0; f[self.OVER] = 1.0
        if ob.get('real') is not None:            # a check of the point itself: the chance that it is a real point
            q = min(max(float(ob['real']), 1e-3), 1 - 1e-3); e *= 2 * q; f *= 2 * (1 - q)
        pz = ob.get('pause')
        if pz is None or pz <= 0:
            pe, gap, pfl = np.ones(self.S), 1.0, 1.0
        else:
            d = lambda m: pause_density(pz, m, P)
            cls = np.array([d(P['pause_in_game']), d(P['pause_new_game']), d(P['pause_ends']), d(P['pause_set'])])
            pc = self.pclass.copy(); pc[pc < 0] = 1
            pe, gap, pfl = cls[pc], d(P['pause_gap']), d(P['pause_false'])
        evw = None
        if ob.get('win') is not None:
            p = min(max(float(ob['win']), 1e-4), 1 - 1e-4)
            if P['temper'] != 1.0:
                p = 1 / (1 + math.exp(-P['temper'] * math.log(p / (1 - p))))
            evw = np.array([2 * p, 2 * (1 - p)])
        return e, f, pe, gap, pfl, evw

    # ------------------------------------------------------------ the passes
    def forward(self, obs, store=True, neutral=False, liks=None):
        """-> (log of the evidence, per-step forward cache [(a, pre1, supp_acts, all_act)], final weights)."""
        P = self.P; pm, pf, K = P['pm'], P['pf'], P['max_missing']
        a = np.zeros((self.S, NC)); a[self.start] = 1.0 / NC
        logZ, alphas = 0.0, []
        act0 = np.array([self.start], np.int32)
        for n_, ob in enumerate(obs):
            if neutral: e, f, pe, gap, pfl, evw = 1.0, 1.0, 1.0, 1.0, 1.0, None
            else: e, f, pe, gap, pfl, evw = liks[n_] if liks else self.lik(ob)
            pre1 = np.zeros((self.S, NC)); cur, cr, wgt = a, act0, 1.0
            supps = [act0]
            for _ in range(K):
                cur = self.push(cur, rows=cr)
                cr = np.flatnonzero(cur.any(axis=1))
                wgt *= pm
                if len(cr): pre1[cr] += wgt * cur[cr]
                supps.append(cr)
            all_act = supps[0] if K == 0 else np.unique(np.concatenate(supps))
            if store:
                # store sliced active rows only so memory is ~15x smaller and posteriors needs no re-slicing
                alphas.append((a[all_act].copy(), pre1[all_act].copy(), supps, all_act))
            r = np.zeros((self.S, NC))
            if len(all_act):
                if np.isscalar(e):
                    r[all_act] = a[all_act] + pre1[all_act]
                    fl_v = r[all_act]
                else:
                    r[all_act] = (a[all_act] * pe[all_act, None] + pre1[all_act] * gap) * e[all_act]
                    fl_v = (a[all_act] + pre1[all_act]) * f[all_act] * pfl
            new = (1 - pf) * self.push(r, evw, rows=all_act)
            if len(all_act): new[all_act] += pf * fl_v
            s = new.sum()
            if s <= 0: return -math.inf, alphas, None
            new /= s; logZ += math.log(s)
            new[new < P['prune']] = 0.0
            a = new; act0 = np.flatnonzero(a.any(axis=1))
        tot = (a[act0] * self.endw(len(obs))[act0, None]).sum() if len(act0) else 0.0
        return (logZ + math.log(tot) if tot > 0 else -math.inf), alphas, a

    def neutral_logz(self, n):
        """forward() with no evidence at all, for n points. By symmetry over (pa, pb, e0) only the 2 serving-team
        parities (t in {0, 1}) matter, so this runs on (S, 2) instead of (S, 16) and extends incrementally on demand."""
        P = self.P; pm, pf, K = P['pm'], P['pf'], P['max_missing']
        cache = self.__dict__.setdefault('_neutral', {})
        key = (pm, pf, P['film_full'], K, P['prune'])
        st = cache.get(key)
        if st is None:
            # Build compact 2-column transition tables once per Space
            if '_n_d0' not in self.__dict__:
                # configs c=0 (t=0) and c=1 (t=1) represent the two serving-team parities
                self._n_pwe0 = self.pwe0[:, :2].copy()
                self._n_pwe1 = self.pwe1[:, :2].copy()
                self._n_spwe = self.set_pwe[:, :2].copy()
                pc = P['pcont']
                self._n_M = np.array([
                    [[pc, 1 - pc], [1 - pc, pc]],  # gpar = 0
                    [[1 - pc, pc], [pc, 1 - pc]],  # gpar = 1
                ])
                self._n_sgpar = self.set_mix // 2
                self._n_ar2 = np.array([0, 1], np.int32)
            a = np.zeros((self.S, 2)); a[self.start] = 0.5
            act0 = np.array([self.start], np.int32)
            tot0 = (a[act0] * self.endw(0)[act0, None]).sum()
            st = dict(a=a, act0=act0, logZ=0.0, dead=False, curve=[math.log(tot0) if tot0 > 0 else -math.inf])
            cache[key] = st
        curve = st['curve']
        if len(curve) > n:
            return curve[n]

        def push2(v, act):
            if len(act) == 0: return np.zeros((self.S, 2))
            dsts, vals_l = [], []
            a0 = act[self.has0[act]]
            if len(a0): dsts.append(self.d0[a0]); vals_l.append(v[a0] * self._n_pwe0[a0])
            a1 = act[self.has1[act]]
            if len(a1): dsts.append(self.d1[a1]); vals_l.append(v[a1] * self._n_pwe1[a1])
            sel = self._set_sel(act, act)
            if sel is not None:
                vals = v[self.set_src[sel]] * self._n_spwe[sel]
                gp = self._n_sgpar[sel]
                for g in (0, 1):
                    ms = np.flatnonzero(gp == g)
                    if len(ms): vals[ms] = vals[ms] @ self._n_M[g]
                dsts.append(self.set_dst[sel]); vals_l.append(vals)
            if not dsts: return np.zeros((self.S, 2))
            all_d = dsts[0] if len(dsts) == 1 else np.concatenate(dsts)
            all_v = vals_l[0] if len(vals_l) == 1 else np.concatenate(vals_l, axis=0)
            flat = (all_d[:, None] * 2 + self._n_ar2).ravel()
            return np.bincount(flat, all_v.ravel(), minlength=self.S * 2).reshape(self.S, 2)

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
            all_act = supps[0] if K == 0 else np.unique(np.concatenate(supps))
            r = np.zeros((self.S, 2))
            if len(all_act): r[all_act] = a[all_act] + pre1[all_act]
            new = (1 - pf) * push2(r, all_act)
            if len(all_act): new[all_act] += pf * r[all_act]
            s = new.sum()
            if s <= 0:
                dead = True; curve.append(-math.inf); continue
            new /= s; logZ += math.log(s); new[new < P['prune']] = 0.0
            a = new; act0 = np.flatnonzero(a.any(axis=1))
            tot = (a[act0] * self.endw(k)[act0, None]).sum() if len(act0) else 0.0
            curve.append(logZ + math.log(tot) if tot > 0 else -math.inf)
        st['a'], st['act0'], st['logZ'], st['dead'] = a, act0, logZ, dead
        return curve[n]

    def endw(self, n):
        """The weight of each state as the last one of the film: the end of the match (film_full), or a film that stops
        early, at any one of its n points."""
        w = np.full(self.S, (1 - self.P['film_full']) / max(n, 1)); w[self.OVER] = self.P['film_full']
        return w

    def viterbi(self, obs, liks=None, alphas=None):
        """The most probable path: a backward pass of maxima, then a walk forward. -> one step for each detected point:
        dict(missing=[(row, winner)], row=the score before it, kind='real'|'false', winner)."""
        P = self.P; pm, pf, K = P['pm'], P['pf'], P['max_missing']
        N = len(obs); psis = [None] * (N + 1)
        psi = np.repeat(self.endw(N)[:, None], NC, axis=1); psis[N] = psi
        use_supp = alphas is not None and len(alphas) == N
        for i in range(N - 1, -1, -1):
            e, f, pe, gap, pfl, evw = liks[i] if liks else self.lik(obs[i])
            if use_supp:
                _, _, supps, all_act = alphas[i]
                pmx = self.pullmax(psi, evw, rows=all_act)
                best = np.zeros((self.S, NC))
                m = np.zeros((self.S, NC))
                if len(all_act):
                    hr = (1 - pf) * e[all_act] * pmx[all_act]
                    hf = pf * f[all_act] * pfl * psi[all_act]
                    best[all_act] = np.maximum(pe[all_act, None] * hr, hf)
                    m[all_act] = np.maximum(gap * hr, hf)
                for k in range(K):
                    rk = supps[0] if K - k == 1 else np.unique(np.concatenate(supps[:K - k]))
                    m = pm * self.pullmax(m, rows=rk)
                    if len(rk): best[rk] = np.maximum(best[rk], m[rk])
                act0 = supps[0]
                psi = np.zeros((self.S, NC))
                if len(act0):
                    mx = best[act0].max()
                    psi[act0] = best[act0] / mx if mx > 0 else best[act0]
            else:
                hr = (1 - pf) * e * self.pullmax(psi, evw); hf = pf * f * pfl * psi
                best = np.maximum(pe[:, None] * hr, hf); m = np.maximum(gap * hr, hf)
                for _ in range(K):
                    m = pm * self.pullmax(m); best = np.maximum(best, m)
                mx = best.max()
                psi = best / mx if mx > 0 else best
            psis[i] = psi
        if use_supp and psis[0][self.start].max() <= 0:
            return self.viterbi(obs, liks=liks, alphas=None)
        row = self.start; c = int(np.argmax(psis[0][row])); steps = []
        for i in range(N):
            e, f, pe, gap, pfl, evw = liks[i] if liks else self.lik(obs[i]); nxt = psis[i + 1]

            def finish(r, c, k):
                pz = pe[r] if k == 0 else gap
                best = (pf * f[r, c] * pfl * nxt[r, c], 'false', None, r, c)
                for j in self.out_edges[r]:
                    w = int(self.e_w[j]); d = int(self.e_dst[j])
                    base = (1 - pf) * e[r, c] * pz * self.PWE[j, c] * (1.0 if evw is None else evw[w])
                    if self.e_mix[j] >= 0:
                        vv = self.M[self.e_mix[j]][c] * nxt[d]; c2 = int(np.argmax(vv)); val = base * vv[c2]
                    else: c2, val = c, base * nxt[d, c]
                    if val > best[0]: best = (val, 'real', w, d, c2)
                return best
            cands = []

            def chain(r, c, k, val, miss):
                res = finish(r, c, k); cands.append((val * res[0], miss, r, c, res))
                if k == K: return
                for j in self.out_edges[r]:
                    w = int(self.e_w[j]); d = int(self.e_dst[j])
                    if self.e_mix[j] >= 0:
                        for c2 in np.flatnonzero(self.M[self.e_mix[j]][c]):
                            chain(d, int(c2), k + 1, val * pm * self.PWE[j, c] * self.M[self.e_mix[j]][c, c2], miss + [(r, w)])
                    else: chain(d, c, k + 1, val * pm * self.PWE[j, c], miss + [(r, w)])
            chain(row, c, 0, 1.0, [])
            val, miss, r, cc, (_, kind, w, d, c2) = max(cands, key=lambda x: x[0])
            row, c = (d, c2) if kind == 'real' else (r, cc)
            steps.append(dict(missing=miss, row=r, kind=kind, winner=w, after=row))
        return steps

    def rows_of(self, steps):
        """Steps whose rows are state tuples -> the same steps with this space's rows (None: not in this space)."""
        ix = lambda t: self.index.get(t)
        return [dict(missing=[(ix(t), w) for t, w in st['missing']], row=ix(st['row']), kind=st['kind'],
                     winner=st['winner']) for st in steps]

    def tuples_of(self, steps):
        T = self.states
        return [dict(missing=[(T[r], w) for r, w in st['missing']], row=T[st['row']], kind=st['kind'],
                     winner=st['winner'], after=T[st['after']]) for st in steps]

    def posteriors(self, obs, alphas, steps, liks=None):
        """A backward pass of sums. -> for each step (p_right, p_winner, p_score, p_false, p_games): the chance that
        the step's winner and score are both right, that its winner is right, that its score is right, that the point
        is false, that its set and games (the points of the game aside) are right.
        For a false step p_right is the chance that it is false."""
        P = self.P; pm, pf, K = P['pm'], P['pf'], P['max_missing']
        N = len(obs); b = np.repeat(self.endw(N)[:, None], NC, axis=1); out = [None] * N
        for i in range(N - 1, -1, -1):
            e, f, pe, gap, pfl, evw = liks[i] if liks else self.lik(obs[i])
            a_s, pre_s, supps, all_act = alphas[i]
            ev = evw if evw is not None else np.ones(2)
            RA = self.pull(b, np.array([ev[0], 0.0]), rows=all_act)
            RB = self.pull(b, np.array([0.0, ev[1]]), rows=all_act)
            e_s = e[all_act]; f_s = f[all_act]
            r_s = (a_s * pe[all_act, None] + pre_s * gap) * e_s
            fl_s = (a_s + pre_s) * f_s * pfl
            RA_s = RA[all_act]; RB_s = RB[all_act]; b_s = b[all_act]
            numA_s = (1 - pf) * r_s * RA_s; numB_s = (1 - pf) * r_s * RB_s; numF_s = pf * fl_s * b_s
            sA, sB, sF = numA_s.sum(), numB_s.sum(), numF_s.sum(); tot = sA + sB + sF
            st = steps[i]; row = st['row']
            if tot <= 0: out[i] = (0.0, 0.0, 0.0, 0.0, 0.0)
            elif st['kind'] == 'false': out[i] = (sF / tot,) * 5
            else:
                nw_s, sw = (numA_s, sA) if st['winner'] == 0 else (numB_s, sB)
                if row is None: out[i] = (0.0, sw / tot, 0.0, sF / tot, 0.0)
                else:
                    pos_i = int(np.searchsorted(all_act, row))
                    if pos_i < len(all_act) and all_act[pos_i] == row:
                        pr_v = nw_s[pos_i].sum() / tot
                        ps_v = (numA_s[pos_i].sum() + numB_s[pos_i].sum()) / tot
                    else:
                        pr_v = ps_v = 0.0
                    same = self.gid[all_act] == self.gid[row]
                    pg_v = (numA_s[same].sum() + numB_s[same].sum()) / tot
                    out[i] = (pr_v, sw / tot, ps_v, sF / tot, pg_v)
            hr_s = (1 - pf) * e_s * (RA_s + RB_s); hf_s = pf * f_s * pfl * b_s
            bn = np.zeros((self.S, NC)); m = np.zeros((self.S, NC))
            bn[all_act] = pe[all_act, None] * hr_s + hf_s
            m[all_act] = gap * hr_s + hf_s
            for k in range(K):
                rk = supps[0] if K - k == 1 else np.unique(np.concatenate(supps[:K - k]))
                m = pm * self.pull(m, rows=rk)
                if len(rk): bn[rk] += m[rk]
            act0 = supps[0]
            b = np.zeros((self.S, NC))
            if len(act0):
                mx = bn[act0].max()
                b[act0] = bn[act0] / mx if mx > 0 else bn[act0]
        return out

    def path_logp(self, obs, steps, liks=None):
        """The log weight of every path with the labels of `steps` (scores, missing points, false points, winners),
        summed over the configurations. exp(path_logp - forward logZ) = the chance that all labels are right."""
        P = self.P; pm, pf = P['pm'], P['pf']
        cur = {self.start: np.full(NC, 1.0 / NC)}; logp = 0.0

        def move(cur, r, w, fac):
            v = cur.get(r); nxt = {}
            if v is None or r is None: return nxt
            for j in self.out_edges[r]:
                if self.e_w[j] != w: continue
                vv = v * self.PWE[j] * fac
                if self.e_mix[j] >= 0: vv = vv @ self.M[self.e_mix[j]]
                d = int(self.e_dst[j]); nxt[d] = nxt[d] + vv if d in nxt else vv
            return nxt
        for i, st in enumerate(steps):
            e, f, pe, gap, pfl, evw = liks[i] if liks else self.lik(obs[i])
            for r, w in st['missing']: cur = move(cur, r, w, pm)
            r = st['row']
            if r is None or r not in cur: return -math.inf
            v = cur[r]
            if st['kind'] == 'false': cur = {r: v * pf * f[r] * pfl}
            else:
                w = st['winner']; pz = gap if st['missing'] else pe[r]
                cur = move({r: v * (1 - pf) * e[r] * pz * (1.0 if evw is None else evw[w])}, r, w, 1.0)
            s = sum(v.sum() for v in cur.values())
            if s <= 0: return -math.inf
            logp += math.log(s); cur = {k: v / s for k, v in cur.items()}
        ew = self.endw(len(steps)); s = sum(v.sum() * ew[k] for k, v in cur.items())
        return logp + math.log(s) if s > 0 else -math.inf


def pause_density(x, m, P):
    med, sg = m
    lx = math.log(x)
    core = math.exp(-0.5 * ((lx - math.log(med)) / sg) ** 2) / (x * sg * math.sqrt(2 * math.pi))
    broad = math.exp(-0.5 * ((lx - math.log(30.0)) / 1.5) ** 2) / (x * 1.5 * math.sqrt(2 * math.pi))
    return (1 - P['pause_broad']) * core + P['pause_broad'] * broad


def mix_matrices(pcont, p_end_skip=0.0):
    """The configuration of the next set from the configuration of the last one (0..3: odd games, odd changes),
    plus matrix 4 for an intra-set game or tie-break end-change boundary (e0 flips with probability p_end_skip)."""
    M = np.zeros((5, NC, NC))
    for gpar in (0, 1):
        for fpar in (0, 1):
            k = gpar * 2 + fpar
            for c in range(NC):
                for c2 in range(NC):
                    pe = (1 - p_end_skip) if CE0[c2] == (CE0[c] ^ fpar) else p_end_skip
                    if pe == 0.0: continue
                    pt = pcont if CT[c2] == (CT[c] ^ gpar) else 1 - pcont
                    M[k, c, c2] = pt * pe * 0.25
    for c in range(NC):
        M[4, c, c] = 1 - p_end_skip
        if p_end_skip > 0: M[4, c, c ^ 8] = p_end_skip
    return M


# ---------------------------------------------------------------- the decoder
_SPACES = {}


def get_space(mode, final, P):
    key = (mode, tuple(final) if final else None, P['ps'], P['pcont'], P['p_end_skip'], P['q_end'], P['tb_to'], P['max_sets'])
    sp = _SPACES.get(key)
    if sp is None:
        if len(_SPACES) > 1200: _SPACES.clear()
        sp = _SPACES[key] = Space(mode, final, P)
    sp.P = P                     # the parameters that do not change the states (pm, pf, the evidence) come from here
    return sp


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
    return dict(set=si + 1, games=[ga, gb], game=ga + gb + 1, tiebreak=kind == 't', points=points_label(a, b, kind))


def decode(points, final=None, variant=None, params=None):
    """points: one dict for each detected point, every key optional:
         start, end (seconds), server (4 chances, players A1 A2 B1 B2) or server_team (the chance that A serves),
         side (the chance of a serve from the right), near (the chance that the server stands at the near end),
         win (the chance that team A won), call (a heard score, the server's score first: '30-15', 'AD-40', '3-2'),
         pause (seconds before the point; else from start and the last end),
         real (the chance that the detection is a real point, from a check of the point itself).
       final: the set scores from the app, e.g. [(6, 3), (4, 6), (7, 6)] or '6-3 4-6 7-6', or None.
       variant: 'adv', 'golden', 'star', or None (choose 'adv' or 'golden' by the evidence).
       -> dict (see the top of this file)."""
    P = dict(DEFAULTS, **(params or {}))
    if isinstance(final, str): final = parse_final(final)
    final = valid_final(final) if final else None
    obs = prepare(points)
    modes = [variant] if variant else ['adv', 'golden']
    tempers = [1.0, 0.6, 0.35] if P['calibrate'] else [P['temper']]
    runs = {}
    for m in modes:
        for t in tempers:
            Pm = dict(P, temper=t)
            sp = get_space(m, final, Pm)
            liks = [sp.lik(o) for o in obs]
            lz, alphas, _ = sp.forward(obs, liks=liks)
            runs[(m, t)] = (lz, alphas, liks)
    (mode, temper), (lz, alphas, liks) = max(runs.items(), key=lambda kv: kv[1][0])
    lzs = np.array([runs[(m, temper)][0] for m in modes], float)
    if np.isfinite(lzs.max()):
        pv = np.exp(lzs - lzs.max()); pv /= pv.sum()
    else:
        pv = np.full(len(modes), 1.0 / len(modes))
    P = dict(P, temper=temper)
    main = get_space(mode, final, P)
    res = dict(variant=mode, variant_p={m: float(x) for m, x in zip(modes, pv)}, temper=temper, log_evidence=lz)

    agree, conflict = 1.0, False
    if final:
        free = get_space(mode, None, P)
        likf = [free.lik(o) for o in obs]
        lzf, alf, _ = free.forward(obs, liks=likf)
        n_a = main.neutral_logz(len(obs)); n_f = free.neutral_logz(len(obs))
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
            fruns = {}
            for m in modes:
                sf = get_space(m, None, P)
                lk = [sf.lik(o) for o in obs]
                flz, fal, _ = sf.forward(obs, liks=lk)
                fruns[m] = (flz, fal, lk, sf)
            mode = max(fruns, key=lambda m: fruns[m][0])
            flzs = np.array([fruns[m][0] for m in modes], float)
            pv = np.exp(flzs - flzs.max()); pv /= pv.sum()
            lzf, alf, likf, free = fruns[mode]
            main = get_space(mode, final, P)
            res.update(variant=mode, variant_p={m: float(x) for m, x in zip(modes, pv)})
        use, use_liks, use_al = (free, likf, alf) if conflict else (main, liks, alphas)
        steps_t = use.tuples_of(use.viterbi(obs, use_liks, use_al))
        spaces = [(main, alphas, lz, agree, liks), (free, alf, lzf, 1 - agree, likf)]
    else:
        steps_t = main.tuples_of(main.viterbi(obs, liks, alphas))
        spaces = [(main, alphas, lz, 1.0, liks)]

    N = len(obs); confs, mps = [], []
    for sp, al, l, wt, lk in spaces:
        if (wt <= 1e-4 and not conflict) or not math.isfinite(l) or len(al) != N:
            confs.append(np.zeros((N, 5))); mps.append(0.0); continue
        steps = sp.rows_of(steps_t)
        confs.append(np.array(sp.posteriors(obs, al, steps, lk)).reshape(N, 5))
        lp = sp.path_logp(obs, steps, lk)
        mps.append(math.exp(lp - l) if lp > -math.inf else 0.0)
    if conflict:
        # the final score and the evidence disagree, and either can be the wrong one: a point is only as sure as
        # the less sure of the two readings (with the final score, and without it)
        conf = np.minimum(confs[0], confs[1]); mp = min(mps)
    else:
        conf = sum(wt * c for (_, _, _, wt, _), c in zip(spaces, confs)); mp = sum(wt * x for (_, _, _, wt, _), x in zip(spaces, mps))
    mp = min(mp, 1.0)
    out = []
    for i, st in enumerate(steps_t):
        row = dict(i=i, false=st['kind'] == 'false',
                   missing_before=[dict(score=score_of(t), winner=TEAMS[w]) for t, w in st['missing']],
                   score=score_of(st['row']), state=st['row'], missing_states=[(t, w) for t, w in st['missing']],
                   winner=None if st['winner'] is None else TEAMS[st['winner']],
                   p_right=float(conf[i, 0]), p_winner=float(conf[i, 1]), p_score=float(conf[i, 2]), p_false=float(conf[i, 3]),
                   p_games=float(conf[i, 4]))
        row['sure'] = row['p_right'] >= P['gate_point']
        out.append(row)
    res['points'] = out
    res['match_p'] = mp
    res['expected_right'] = float(conf[:, 0].mean()) if N else 1.0
    res['gate'] = {'pass': bool(res['expected_right'] >= P['gate_share'] and not conflict),
                   'share_needed': P['gate_share'], 'point_p_needed': P['gate_point']}
    res['end_state'] = end_state(steps_t)
    return res


def end_state(steps_t):
    """The score after the last detected point of the decoded sequence (a state tuple)."""
    if not steps_t: return (0, 0, 0, 'g', 0, 0)
    return steps_t[-1].get('after')


if __name__ == '__main__':
    if len(sys.argv) < 2: sys.exit(__doc__.split('\n\n')[0] + '\n' + __doc__.split('\n\n')[1])
    pts = json.load(open(sys.argv[1])); pts = pts.get('points', pts) if isinstance(pts, dict) else pts
    fin = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] not in VARIANTS else None
    var = next((a for a in sys.argv[2:] if a in VARIANTS), None)
    r = decode(pts, fin, var)
    for p in r['points']:
        s = p['score']
        if p['false']: print(f"{p['i']:4d}  false point                     p={p['p_right']:.3f}"); continue
        for m in p['missing_before']: print(f"      missed point at set {m['score'].get('set')} {m['score'].get('games')} {m['score'].get('points')}, won by {m['winner']}")
        print(f"{p['i']:4d}  set {s['set']} games {s['games'][0]}-{s['games'][1]} points {s['points']:>6s}  won by {p['winner']}  p={p['p_right']:.3f}{'  sure' if p['sure'] else ''}")
    print(f"rule at 40-40: {r['variant']} {r['variant_p']}; match_p {r['match_p']:.3f}; gate {'pass' if r['gate']['pass'] else 'fail'}"
          + (f"; final score agrees {r['anchor_agrees']:.3f}" if 'anchor_agrees' in r else ''))
