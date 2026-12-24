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
to destroy it. The rules drop the doubt from before hit `k` only when **two answers** follow it: hit `k+1` by the other
team, and hit `k+2` by the first team again. Each answer comes across the net, at most 3.5 s after the hit that it answers,
and what lies between lets the ball live. One answer is not enough: on the development film a hit of a dead ball was
answered by the other team on 2 of 18 points. So `k` is at most the second hit before the last one.

- **`eps` has no default.** It is the chance that the ball was already dead at hit `k` although `k+1` and `k+2` both
  answered (they played on after a fault that nobody called). Not given: nothing is forgotten and `missing` says so. No
  film has proved a value. With `eps` of 0.01 or more no call that uses it is `sure`.
- **The forget has a weight, not a switch.** The weight is the chance that both answers are real: a racket, of the right
  team, from the right side of the net. On that weight the call starts from "the ball is live, team X hit it at `k`". On the
  rest the whole list counts, with nothing forgotten.
- **An end, a let or a serve fault that was seen before `k` stays in the sum.** Play that went on makes it less probable
  against the live part of the list, by the factor `eps`. What the list leaves unknown before `k` helps neither, however
  much that is: a long gap before the end that was seen does not remove it. When nothing before `k` can be read, nothing is
  forgotten. `eps` 0 with an end that was seen is a contradiction: the call is not `sure`, and `missing` says so.
- **The serve is never forgotten** near the start: with a marked serve, `k` is at least the third turn after it, so the
  serve number, the box, a let and a fault stay. In a list with no marked serve, the two hits before `k` must be answered.

### The last exchange: one answer (`eps1`)

Most points end soon after the last exchange, so two answers often do not exist there. With `eps1` ONE answer is enough at the last
exchange: hit `k`, and hit `k+1` by the other team, across the net, at most 3.5 s later, with the ball alive between them.

- **`eps1` has no default.** It is the chance that two knocks of a dead ball look like an exchange. Not given: nothing changes.
- **A first value is 0.11, and it is a guess.** Base: on 2 of 18 hand-labelled points of one film the other team answered a hit of
  the dead ball. In the finder files of 17 points of the same film it is 1 of 17 (0.06). The result moves with the value:
  on 19 points, the mean chance of the right team is 0.522 without it, 0.554 at 0.05, 0.548 at 0.11 and 0.534 at 0.2. On 12 long
  rallies it is 0.503, 0.530, 0.522 and 0.510. Three of these rallies are also in the 19 points. So few points prove no gain.
- It costs at least `ONE_CONTACT_DOUBT`, also when `eps1` is 0. So no call becomes `sure` because of it.
- An end that was seen before `k` stays in the sum (Bayes, by the factor `eps1`), and it keeps its winner. What was unknown when
  that end was seen counts as an end too. Half of what is unknown at `k` counts against the seen end.
- `k` is never the serve, and never a hit that may be a serve.
- `evidence` says that `eps1` was used, and `without_eps1` gives the reading without it.
- **It makes the calls bolder, in both directions.** On the 19 points it also moves two or three calls to the wrong team, and on the 12 rallies three or four, most of all
  when the last hit of the point is missing from the list.

### A ball that bounces away (the bounce train)

Three or more bounces that get shorter and shorter are one ball that nobody touched (`_train`). Then no hit lies between them, the
second one ended the play, and nothing after it counts. The rules compare with a ball that was hit somewhere between:

- each time is about 0.80 of the time before it (standard deviation 0.08);
- the places lie on one line, with less speed after each bounce;
- the finder's speed up after a bounce (`vz_out`) says when the ball comes down again (`2 v / g`).

The answer is a chance, 0.97 at most. The rest of the weight reads the list as it is. Limits: the first time is at most 1.0 s, a hit
lies before the train, and another contact inside breaks it as far as that contact is real. When only a serve lies before the train,
the contacts after it stay, because a second serve may follow. Two bounces stay the ordinary case. Base: 10 dead balls of one film,
32 of 36 ratios in 0.61 to 0.98. The widths are guesses. The test lives in the rules and not in the adapter, because it changes the
meaning of the list (where play ended), and it must work for each finder.

**Two bounces in a row more than 2.5 s apart are no double bounce** (`SECOND_BOUNCE_S`). The ball would have been down before, so a
contact between them is missing, whatever `link_p` says. The call opens there. Base: the fastest of 287 bounces of one film went up
at 10.0 m/s and came down after 2.03 s.

**A ball does not leave a wall faster than it came** (`WALL_GAIN`). When it crosses the net, meets the glass or the fence and then goes
more than 1.2 times as fast to a bounce or to the net, a hit is missing there. The call opens, whatever `link_p` says. Each distance
is taken two standard deviations to the safe side. Base: 36 wall contacts of one film, 31 under 0.9 and five over 1.4. One lost hit
(a rally of the development film) asked for this rule.

### When play had stopped (`t_stop`, `t_stop_s`)

`t_stop` says "play had stopped by this time" and `t_stop_s` is its error (one standard deviation, over 0), from a detector
that looks at all four players in the same way. It does not say who won. It works in one direction only:

- **It must never lie before the deciding event. About 0.6 to 1.0 s after the event is best.** An experiment with 17 points and
  labelled times measured this. A stop 0.85 to 2.0 s too early gave sure and wrong calls when the list also said that its gaps
  hide nothing. A stop more than 1 s after the event gave fewer sure calls. The error must be true: the event must lie 2.33
  times `t_stop_s` before `t_stop`, or no call is sure.
- Contacts after it are not rally contacts. Near it, each contact counts with its chance. After it, nobody played on.
- A knock after it does not say that play went on, with one exception. After one bounce the ball may still be up for 2.5 s
  (`SECOND_BOUNCE_S`), so a hit in that time may be the return, and the call stays open.
- When it lies in a stretch where the ball is not seen, the doubt of the whole stretch stays: the end may have been cut off.
- It proves nothing about the contacts **before** it. They may be hits of a dead ball.
- It is not believed against the list. When the contacts after it go on as a rally across the net, the call stays open. With `eps1`
  it opens only in part: a false `t_stop` (3%) stands against two knocks that look like an exchange (`eps1` for each answer).
- With no `t_stop_s`, or one of 0 or less, it is not used, and `missing` says so (also on a `sure` call).

### What stays open by design

One wrong contact must not make a confident wrong call, whatever `conf` the finder states for it. So where the outcome turns
if one stated contact of the ending is wrong, 3% (`ONE_CONTACT_DOUBT`, a guess) stays on that, and the call is not `sure`.
The outcome is the winner, a let, a first-serve fault, or "unknown", so this also guards a let and a fault. The 3% goes to
the team that would win then, or to "unknown". A contact with no stated doubt (typed by hand) is taken as a fact. `missing`
names the reason.

**So today no list whose contacts all carry a stated doubt is ever `sure`**, at any `conf`: every ending rests on its last hit,
and if that one hit is not real, nothing is known. What a finder gives are soft chances for `decode.py`. A `sure` call needs a
second witness for the last hit, which the input has no key for. The doubts are:

| The call rests on | This doubt goes when |
|---|---|
| a hit after one bounce that wins the point: a second bounce before it may be missing | never |
| a last hit that wins the point: it may be a body and not a racket | `kind_probs` has the key `body` |
| the flight after the last hit, except into the net or onto the hitter's own floor: a player may have touched the ball | a gap solver gives `untouched_p` on the next contact |
| one racket, floor, glass, net, fence or body contact that turns the outcome when it is not there or is of the kind next to it | never: a second contact must agree |
| a ball that comes back over the net off the glass (a missing hit of the other team looks the same) | never |
| a ball that comes down outside the court on the side of the hitter after 0.9 s | never |
| a ball that touched the net, with the first bounce on one side and the later ones on the other (it may have spun back, rules 14.1e and 14.1g) | never |
| a ball that touched the tape, with the first bounce within its own stated error of the net | the net contact is too low for the ball to cross |
| one bounce after the last hit and then nothing: the last hit is a winner, or the knock of a ball that was dead before it | `played_on` or `t_stop` is given |

`untouched_p` is as good as the finder that states it. If it is false, the call is wrong: the same contacts are a right list
of another point, and no rule can see the difference.

Three more rules on the ball. After a contact with the net that is too low for the ball to cross, the clearest of the
bounces that follow within 1.2 s of each other can prove that it fell on the side of the hitter, as far as the net contact is
real and the first bounce does not lean to the other side. A later bounce on the other side counts against it only as far as its
error lets it: 1 cm over the line with an error of 12 cm says next to nothing. After a contact at the tape only the first bounce counts. A
serve that touches the net too low to cross it is a fault, also when the list then shows a hit by the receiver. And a ball
that leaves the court with no bounce in the other half loses the point for the hitter, on whichever side it comes down
(rules 13.1g and 13.1l).

**The soft calls say too little, not too much.** On made-up points with known error rates, no group of calls from 0.5 to 1.0
is right less often than it says (`test_point_attacks.py`), also when 20% or 40% of the points have a knock of the dead ball
after the end. Many say too little: what the rules leave open counts as a coin, and many a missed contact does not change
the winner. `p_win` goes to `decode.py` as it is. One corner is the other way: with a finder that misses 6% of the contacts,
invents 5% and swaps 2%, calls of 0.90 to 0.95 for "own floor" say 0.92 and are right in 0.87 (448 calls). A winner whose last
hit was missed looks the same, and the rules do not weigh how often each ending happens.

It returns `ended`, `p_ended`, `reason` (`net`, `out`, `own_floor`, `glass_or_fence_before_floor`, `two_bounces`,
`not_returned`, `body`, `serve_fault`, `let`, `unknown`), `p_win` for teams `A` and `B`, `sure` (ball-proven
probability >= 0.99), `evidence`, `missing`, and `decode_obs` (ready for `decode.decode()`). Live `unseen` gaps pull
probabilities toward 0.5, weak evidence nudges only what the ball leaves open (never overturning a ball call or making
one sure, and partner racket taps move nothing), and `change_of_ends` / `new_server` move `p_ended` only.

### Known limits

- Four places choose with a cut-off at 0.5: which contacts are looked at as hits (`_hits`), who hit (`_hitter`), the two
  answers before `k` in a list with no marked serve, and whether the ball can live between `k` and `k+2`
  (`_forget_start`). More certain input never lowers a call there, but a call can jump at 0.5.
- When one wrong contact would turn the outcome into a let or a first-serve fault, the 3% goes to "unknown" and not to
  that outcome.
- A `t_stop` that is too early, just before one slow return (over 3.5 s after the hit), is not contradicted by the list. The same
  holds for one hit more than 2.5 s after the first bounce. On point 93 of the development film this still gives a sure and
  wrong call, when the stop lies 0.85 to 1.95 s before the event and every contact and gap is stated as certain.
- **A missing last hit can still turn the call.** `eps1` cannot see it: the last exchange in the list is then an earlier one. When a player
  volleys the ball into the own wall and that hit is missing, the list looks like a ball hit straight into the wall. The wrong team then
  gets up to 0.94 at the present caps, and up to 0.98 when the finder states every contact as certain. In the same way a missing wall contact
  before a row of bounces gives the wrong team up to 0.975 and 0.985. In these tests no such call is `sure`. A false statement that a
  gap hides nothing (`link_p` 0.999 with certain contacts, put in by hand) did make such calls sure on two rallies of the film.
- `eps1`, the train and `SECOND_BOUNCE_S` rest on one film. Measure them again on a second film.
- The serve of the next point, when it is in the list and not marked as a serve, can count as an answer.
- A racket contact so late after `serve_t` that a serve and its return fit before it can be the serve or the third hit.
  `from_finder.py` takes it for the serve when its place fits and no hit lies before it, with a gap before it, so the call is open.
- A knock of the dead ball that bounces twice, after an end that was not seen, looks the same as a winner.
- Weak contacts in a row, with no bounce or hit between them, each doubled the number of states when their `link_p` differ
  (60 of them filled 20 GB). `_join_dust` now joins all live states that differ only in their miss risk (`DUST` 2.0), which
  moves no result by 1e-9 (`test_dust`, `test_many_weak_contacts`). Other growth of the states is not ruled out.
- When later contacts contradict an end, that end becomes "unknown", in the step that makes it. What is still live stays live, and the
  walk reads to the last contact. For that, a reason counts however little of the list it holds. It never closes a call. One knock
  after a double bounce does not contradict it.

Note: the 19 lists in `owner_verdict_cases.json` were typed by hand from the owner's words and do not test the film.

```bash
~/kicksmash/venv/bin/python scripts/score/test_point_rules.py            # rules, uncertainty, gaps, forgetting, the end of a point, t_stop, 20k property test, 19 cases
~/kicksmash/venv/bin/python scripts/score/test_point_attacks.py          # one wrong or missing contact in a list: no confident wrong call; soft calls (about 5 minutes)
~/kicksmash/venv/bin/python scripts/score/test_point_attacks.py table    # the counts for each class of attack
~/kicksmash/venv/bin/python scripts/score/test_from_finder.py            # the adapter from_finder.py
```

