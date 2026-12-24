# scripts/score: the running score from weak evidence

`decode.py` joins weak evidence for each detected point with the rules of padel and finds the most probable
running score. The rules work as an error-correcting code: who serves, the serve side, the end of the court, when
the server changes and when the ends change all follow from the score. `simulate.py` measures, on random matches,
how good each kind of evidence must be. The results are in `handoff/analysis/score-decoder-sim.md` on the Mac.

No film, no network, numpy only.

```bash
~/kicksmash/venv/bin/python scripts/score/test_decode.py                 # the tests (plain Python)
~/kicksmash/venv/bin/python scripts/score/decode.py points.json "6-3 4-6 7-6" golden
~/kicksmash/venv/bin/python scripts/score/simulate.py quick              # 60 matches a cell, ~2 minutes
~/kicksmash/venv/bin/python scripts/score/simulate.py 2000 workers=15    # the full tables (2000/cell core, 1000/cell ablations)
```

The input of `decode.decode(points, final, variant)` is one dict for each detected point. Every key is optional:
`start`, `end`, `server` (four chances: A1 A2 B1 B2) or `server_team`, `side` (the chance of a serve from the
right), `near` (the chance that the server is at the near end), `win` (the chance that team A won), `call` (a heard
score, server first: `30-15`, `AD-40`, `3-2` in a tie-break), `pause`, `real`. The rule at 40-40 is `adv`,
`golden` or `star` (the names of `scripts/highlights/score_engine.py`), or `None` to choose from the evidence.

The output gives, for each point, the score before it, its winner, false points, missed points, and `p_right`
(the chance that its winner and its score are both right). The match gate passes when the expected share of right
points is 0.99 or more and the typed final score agrees with the evidence. When the gate fails, the app shows only
the set scores.

The model is described at the top of `decode.py`; what the simulation assumes is at the top of `simulate.py` and in
the report.

## Point-end rules (`point_rules.py`)

`point_rules.py` sits between a 3D ball/contact finder and `decode.py`. Given one point's court ends, server metadata,
ordered list of ball contacts (`racket`, `floor`, `glass`, `fence`, `net`, `body`, `unseen` — each with court
coordinates, per-axis standard deviations, existence confidence, and optional `link_p` and `exit_via`), post-contact
tracking (`followed_for`, `played_on`, `ball_left_picture`, top-level `link_p`), and optional weak evidence
(`behaviour`, `change_of_ends`, `new_server`), `evaluate_point(point, miss_rate=...)` propagates uncertainty through
the official 2026 FIP serve and rally rules.

`miss_rate` has no default (accepts one float or a dict per contact kind): if omitted, `sure` is `False` and `missing`
says why. To keep the sure share useful when a ball finder occasionally misses contacts, each contact (and the
post-contact stretch) may carry `link_p` — the probability from a physical trajectory fit that no contact was missed in
that flight stretch — which replaces `miss_rate` on that stretch. Contacts are sorted by `t`, duplicate same-kind finds
close in time/space are merged (keeping the higher `conf`), and different-kind contacts closer than 1.5 frames
(`frame_dt`, default 1/59.94 s) branch 50/50.

What the caller (the ball finder) must give before a call can be `sure`; an independent review measured these:

- **`link_p` on the first contact too.** Before the serve hit there is no flight to fit, so the finder must say by
  other means that no earlier serve was missed (for example: the players stood still until the hit). With a
  `miss_rate` of 1% or more and no `link_p` on the first contact, no call is ever sure.
- **`link_p` must be true.** Where it says 0.999, at most about 1 stretch in 200 may hide a contact. With 0.999 on
  every stretch, the wrong share of sure calls is a little under half of the real share of missed contacts
  (2% missed: 0.88% wrong; 5% missed: 2.3% wrong). Measure it on film before a `sure` is used.
- **`link_p` and `who_p` of about 0.999** are needed before rally calls become sure in useful numbers: two stretches
  and one hitter at 0.995 already give 0.985, under the limit of 0.99.
- **Error sizes must be true.** Sizes that are 1.5 times too small already break the 1% limit on close serve calls.
- **`conf` has a silent default:** a contact with no `conf` counts as certain. `miss_rate` and `who_p` have none.
- A net serve that lands in the box and leaves through the door of a court without outside play (or by an exit that is
  not known) is never sure: rules 7.1f and 9.1a of the 2026 text disagree there.
- Constants marked as guesses in the code (`FOLLOW_TAU`, `UNSEEN_LAMBDA`, `PLAY_AFTER_SERVE_FAULT_LR`, the merge window
  of a double find) are to be measured on film.

### A long rally: what may be forgotten, and at what price (`eps`)

Every contact with a doubt and every stretch with a `link_p` under 1 takes something from the call, so a long rally used
to destroy it. The rules now drop the doubt from before hit `k` when hit `k` was **answered**: hit `k+1` is a racket hit by
the other team, from the other side of the net, at most 3.5 s later, and what lies between the two lets the ball live. If
the other team hits the ball back in play, the point had not ended before `k`.

- The call then starts from "the ball is live, team X hit it at `k`". The chance of that is `(1 - eps)` times the chance
  that `k` is a real hit by X. Hit `k+1` and all that follows count as before.
- **`eps` has no default.** It is the chance that the point had in truth ended before `k` although the other team answered
  (they played on after a fault that nobody called). Not given: nothing is forgotten and `missing` says so. No film has
  proved a value: 0 in 32 rallies says only that it is under 9.2%. With `eps` of 0.01 or more no call that uses it is `sure`.
- **The last hit is never the start.** Nobody answered it, so it may be the knock of a dead ball (7 of 19 points on the
  development film have one, and speed and delay do not tell it from a live shot).
- **The serve is never forgotten** while the last hit or the one before it is the serve or the return: the serve number,
  the box, a let and a fault stay. In a list with no marked serve, two answered hits must come before `k`.
- An end that was **seen** before `k` is not forgotten. Play that went on makes it less probable, by the factor `eps`.

### When play stopped (`t_stop`, `t_stop_s`)

`t_stop` is the time when play stopped and `t_stop_s` its error (one standard deviation), from a detector that looks at all
four players in the same way. It does not say who won. Contacts after it are not rally contacts; near it, each contact
counts with its chance. It also stands for `played_on=False`. The error must hold the time that players need to
react: a `t_stop` that is later than the knock of a dead ball, with a small error, turns that knock into a live hit.

### What stays open by design

One wrong contact must not make a confident wrong call, whatever `conf` the finder states for it. So where the winner turns
if one stated contact of the ending is wrong, 3% (`ONE_CONTACT_DOUBT`, a guess) stays on that, and the call is not `sure`.
A contact with no stated doubt (typed by hand) is taken as a fact. `missing` names the reason. Open are:

| The call rests on | It can become sure when |
|---|---|
| a hit after one bounce that wins the point: a second bounce before it may be missing | `t_stop` says that play still went on |
| a last hit that wins the point: it may be a body and not a racket | `kind_probs` has the key `body` |
| the flight after the last hit, except into the net or onto the hitter's own floor: a player may have touched the ball | a gap solver gives `untouched_p` on the next contact |
| one racket, floor, glass, net or fence contact that turns the winner when it is not there or is of the kind next to it | never: a second contact must agree |
| a ball that comes back over the net off the glass (a missing hit of the other team looks the same) | never |
| a ball that comes down outside the court on the side of the hitter after 0.9 s | never |

`untouched_p` is as good as the finder that states it. If it is false, the call is wrong: the same contacts are a right list
of another point, and no rule can see the difference.

Two more rules on the ball. After a contact with the net, the clearest of the bounces that follow within 1.2 s of each
other says on which side the ball fell. And a ball that leaves the court with no bounce in the other half loses the point
for the hitter, on whichever side it comes down (rules 13.1g and 13.1l).

**The soft calls say too little, not too much.** On lists with known error rates, calls stated at 0.90 were right in 90% to
99% of the cases (`test_point_attacks.py`): what the rules leave open counts as a coin, and many a missed contact does not
change the winner. `p_win` goes to `decode.py` as it is.

It returns `ended`, `p_ended`, `reason` (`net`, `out`, `own_floor`, `glass_or_fence_before_floor`, `two_bounces`,
`not_returned`, `body`, `serve_fault`, `let`, `unknown`), `p_win` for teams `A` and `B`, `sure` (ball-proven
probability >= 0.99), `evidence`, `missing`, and `decode_obs` (ready for `decode.decode()`). Live `unseen` gaps pull
probabilities toward 0.5, weak evidence nudges only what the ball leaves open (never overturning a ball call or making
one sure, and partner racket taps move nothing), and `change_of_ends` / `new_server` move `p_ended` only.

Note: the 19 lists in `owner_verdict_cases.json` were typed by hand from the owner's words and do not test the film.

```bash
~/kicksmash/venv/bin/python scripts/score/test_point_rules.py            # rules, uncertainty, gaps, forgetting, t_stop, 20k property test, 19 cases
~/kicksmash/venv/bin/python scripts/score/test_point_attacks.py          # one wrong or missing contact in a list: no confident wrong call (about 2 minutes)
~/kicksmash/venv/bin/python scripts/score/test_point_attacks.py table    # the counts for each class of attack
~/kicksmash/venv/bin/python scripts/score/test_from_finder.py            # the adapter from_finder.py
```

