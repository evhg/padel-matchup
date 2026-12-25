# scripts/score: the running score from weak evidence

`decode.py` joins weak evidence for each detected point with the rules of padel and finds the most probable
running score. The rules work as an error-correcting code: who serves, the serve side, the end of the court, when
the server changes and when the ends change all follow from the score. `simulate.py` measures, on random matches,
how good each kind of evidence must be. The results are in `handoff/analysis/score-decoder-sim.md` on the Mac.

No film, no network, numpy only.

```bash
~/kicksmash/venv/bin/python scripts/score/test_decode.py                 # the tests (plain Python)
~/kicksmash/venv/bin/python scripts/score/decode.py points.json          # the film alone: the main way
~/kicksmash/venv/bin/python scripts/score/decode.py points.json "6-3 4-5" golden   # with a typed score, an option
~/kicksmash/venv/bin/python scripts/score/simulate_games.py run out.json # the game score from the film alone (goes on where it stopped)
~/kicksmash/venv/bin/python scripts/score/simulate_games.py table out.json
~/kicksmash/venv/bin/python scripts/score/simulate.py quick              # the point score: 60 matches a cell, ~2 minutes
~/kicksmash/venv/bin/python scripts/score/simulate.py 2000 workers=15    # the full tables (2000/cell core, 1000/cell ablations)
```

`slow_reference.py` is a slow second version of the same model, written in another way. Only the tests use it.

The input of `decode.decode(points, final, variant)` is one dict for each detected point. Every key is optional:
`start`, `end`, `server` (four chances: A1 A2 B1 B2) or `server_team`, `side` (the chance of a serve from the
right), `near` (the chance that the **server** is at the near end), `near_team` (the chance that **team A** is at the near
end; it needs no server), `ends_changed` (the chance that the teams changed ends since the last detected point, for a
change that is seen without knowing which team is which; it makes the run about 1.5 times as long), `win` (the chance that
team A won), `call` (a heard score, server first: `30-15`, `AD-40`, `3-2` in a tie-break), `pause`, `real`. The rule at
40-40 is `adv`, `golden` or `star` (the names of `scripts/highlights/score_engine.py`), or `None` to choose from the
evidence. `win_measured: True` says that this `win` comes from a reader that was measured on labelled points: the doubt that the
match gives to the other winner evidence (the ball votes) does not touch it. Give it only with a chance that was really
measured, because the decoder believes it: with a reader that says 0.99 and is right 0.90, `games_sure` is under 99% right. The output
repeats it at each point (`win_measured`) and counts it at the top. A chance of 0.5 says nothing. Do not give the same observation in two keys: the decoder counts it twice.

**Bad input is an error.** A chance that is no number from 0 to 1 (also NaN, a string, `True`), a `server` that is not four chances with
the sum 1, a time that is no number, or a `win_measured` that is not a real `True` or `False` gives a `ValueError` with the number of the
point and the name of the field. Nothing is repaired and nothing is dropped in silence. `None` is the same as no key.

`final` is `None` (the film alone) or 1 to 5 typed sets, of which the last may be unfinished. From the film alone the film
is a row of up to 7 sets that may stop at any point.

### The game score and its gate

- `p_games` of a point is the chance that its set and games score is right. `games_sure` is true from 0.995 (from 0.99 with a typed score).
- `p_right` is the chance that its winner and its point score are right too. `sure` is true from 0.995 (from 0.99 with a typed score).
- A detected point that the decoder calls false shows no score. It is never `games_sure` and never `sure`.
- No point with a score (an empty film, thirty warm-up feeds): both shares are 0 and both gates fail.
- `games` lists the games of the decoded sequence, with the chance that the winner is right and that the borders are.
- `games_expected` is the mean `p_games` of the points that show a score. `gate.games_pass` is true from 0.99.
- `gate.pass` is the gate of the point score. It did not change.

What the evidence must be, and how safe `games_sure` is, stands in `handoff/analysis/game-score-reader/report.md` on the Mac.
In short: a new server or a change of ends shows that a game ended, and never who won it. The team that wins the last point of
a game wins the game, so the game score needs the winner of the last point of each game (about 25 points of a match).
`simulate_games.py run out.json set=last` measures how good that reader must be.

- From the film alone, a change of ends that players skip has the pause of an ordinary new game (`pause_skip`). On the film of
  18 November each pause with a change of ends was 52 to 100 seconds, and 18 of the 19 others were 14 to 23 seconds.
- From the film alone the decoder also chooses, by the evidence, between three qualities of the point finder (`finder`: 1%, 3% or 10%
  missed and false), and between an ordinary third set and one tie-break to 10 points (`super_tb`; the state kind is then `s`, the game has
  `super_tiebreak: True`, and `super_tb_p` is the chance). The rest of a game can be missing as a whole (`p_lost`), but only in a long
  pause. A caller who gives `pm` gets exactly that `pm`, and no missing game.

### Known limits of the decoder

- A tie-break to 10 points is known only as the third set, and only from the film alone.
- A film of more than 7 sets does not fit, and its last scores are wrong.
- A set always has a tie-break at 6-6. Players who stop a set at another score (5-5, or a set to 4) do not fit.
- **`games_sure` holds only when the stated quality of each reader is honest.** With a reader that says more than it can do, less
  than 99% of the sure points can be right. Two cases of the simulation (60 matches each) stay under it: a server reader that says
  0.99, is right 0.85 and is wrong in runs of 6 points gives 98.64%, and a winner reader that says 0.99, is right 0.90 and has
  `win_measured: True` gives 98.50%. **So measure each reader on labelled points before the decoder may trust its stated quality.**
- The errors of a reader are taken as independent from point to point. A reader that is wrong in long runs, or that favours
  one team, is worse than its numbers say.
- `p_games` counts a detected point that is false as "not right".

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
  the dead ball. In the finder files of 17 points of the same film it is 1 of 17 (0.06). The result moves with the value. On 19 points
  the mean chance of the right team is 0.513 without it, 0.539 at 0.05, 0.535 at 0.11 and 0.522 at 0.2. On 12 long rallies it is 0.502,
  0.519, 0.513 and 0.502. Three of these rallies are also in the 19 points. **On the 9 others it is 0.503 without it and 0.494 at 0.11, worse
  than a coin** (0.498 at 0.05, 0.499 at 0.2). So `eps1` stays off by default.
- **It costs at least `ONE_CONTACT_DOUBT` in every path**, also when `eps1` is 0, and also when nothing before `k` was seen or unknown.
  So `eps1` 0.0 is not the same as "not given": at 0.0 the exchange is used, for 3%.
- **No call is `sure` because of it.** Every outcome of a reading that uses it counts as unproven. When the call is `sure` without it,
  the rules keep that reading and say so in `evidence`.
- A value that is no number from 0 to 1 is broken input: it is not used, and the call is not `sure`.
- An end that was seen before `k` stays in the sum (Bayes, by the factor `eps1`), and it keeps its winner. What was unknown when
  that end was seen counts as an end too. Half of what is unknown at `k` counts against the seen end.
- `k` is never the serve, and never a hit that may be a serve.
- `evidence` says that `eps1` was used, and `without_eps1` gives the reading without it.
- **It makes the calls bolder, in both directions.** At 0.11 the calls that lean more than 0.01 to the wrong
  team go from 1 to 4 on the 19 points, and from 0 to 3 on the 12 rallies, most of all when the last hit of the point is missing from
  the list. The highest is 0.66 for the wrong team. The simulation does not show this error. Its finder is honest about what it misses, and its
  test looks only at groups of 30 calls or more. Do not read these calls as good chances yet.

### A ball that bounces away (the bounce train)

Three or more bounces that get shorter and shorter can be one ball that nobody touched (`_train`). **Such a row proves one thing: no hit is
hidden inside it.** So the rules raise `link_p` of the bounces after the first one to the chance of the row, when the list says less.
They change nothing else: no `conf`, no kind, not the doubt before the first bounce, not the one-contact doubt, and not what follows the
row. The first bounce may still be the glass, or not be real. The call never gets more than the same list with only these `link_p` at 1.

The chance is 0.97 at most. It is the product of:

- the fit, against a ball that was hit somewhere between. Each time is about 0.80 of the time before it (standard deviation 0.163, from
  all 38 ratios in the parts of 12 rows of one film that fit; 18 more ratios lie in parts that do not fit). The places lie on one line, with less
  speed after each bounce. The finder's speed up after a bounce (`vz_out`) says when the ball comes down again (`2 v / g`);
- the chance that each time is shorter than the one before it, so equal times get a half at most;
- the chance that all bounces lie on one half of the court;
- the chance that each bounce is a real bounce on the floor. Three bounces at 0.55 give 0.17 at most;
- the chance that another contact inside the row is not real (`1 - conf`, whatever its kinds), and that a stretch with no sight inside it hides nothing.

No row: a first time over 1.0 s, a time under 0.15 s (the ball rolls), or a bounce with no place or no error of it. Only the last row of the
list counts, and only with a hit before it. A row that says no more than the `link_p` of the list is not used at all. When play goes on after it (a serve, an answered hit, or any hit when only a serve lies before the row), it
says nothing: a ball also bounces away after a first-serve fault.

### Contacts that must be missing

Two signs show that the list lacks a contact:

- **Two bounces in a row more than 2.5 s apart are no double bounce** (`SECOND_BOUNCE_S`). The ball would have been down before. Base: the
  fastest of 287 bounces of one film went up at 10.0 m/s and came down after 2.03 s.
- **A ball does not leave a wall faster than it came** (`WALL_GAIN`). When it crosses the net, meets the glass or the fence and then goes more
  than 1.2 times as fast to a bounce or to the net, a hit is missing there. The whole speed counts, up and down too, because a high lob
  turns its speed down into speed along the floor. The errors of the places decide how far the rule counts: 2 p - 1, with p the chance that
  the ball was that fast. The rule says nothing when a height or its error is not stated, or when the ball flies more than 2.5 s after the wall.

Then a share of the **whole call** goes to unknown: the chance that these contacts are real and of their kind (for the wall also that the ball was that
fast), times the chance that the ball was live there. So the rule acts the same on every branch. It never raises the leader and never puts the other team over 0.5, in `p_win` and in `ball_p_win`:
the share it opens counts as a coin, and weak evidence does not move that share. A let or a first-serve fault stays what it is and becomes
unproven, so the rule never makes an ended point of it. It does not lower the call for what `eps1` made unknown already.
On the 31 finder files of one film the wall rule fires in one file only: rally 1455, the rally that
asked for it. Without `eps1` it moves no call by 0.001. With `eps1` 0.11 it opens 0.23 and then 0.04 of the weight there, and rally 1455 goes from
0.72 to 0.66 for the wrong team. **A rule that acts on
one known rally proves nothing.** The rule on two bounces reaches 0.2 in 10 files. Without `eps1` it moves one call by more than 0.01: point 3,
from 0.556 to 0.542 for the wrong team.

### When play had stopped (`t_stop`, `t_stop_s`)

`t_stop` says "play had stopped by this time" and `t_stop_s` is its error (one standard deviation, over 0), from a detector
that looks at all four players in the same way. It does not say who won. It works in one direction only:

- **It must never lie before the deciding event. About 0.6 to 1.0 s after the event is best.** An experiment with 17 points and
  labelled times measured this. A stop 0.85 to 2.0 s too early gave sure and wrong calls when the list also said that its gaps
  hide nothing. A stop more than 1 s after the event gave fewer sure calls. The error must be true: the event must lie 2.33
  times `t_stop_s` before `t_stop`, or no call is sure.
- Contacts after it are not rally contacts. Near it, each contact counts with its chance. After it, nobody played on.
- A knock after it does not say that play went on, with one exception. After one bounce the ball may still be up for 2.5 s
  (`SECOND_BOUNCE_S`), so a hit in that time may be the return. It counts by its chance, with no cut-off. **It can turn a call, not only open it**: it
  speaks against "not returned", and it does not speak against an end that was seen before it. So one team loses weight and the other does not.
- A knock after it that may not be real (a `conf` below 1) never makes a call `sure` that is not `sure` without that knock.
- When it lies in a stretch where the ball is not seen, the doubt of the whole stretch stays: the end may have been cut off.
- It proves nothing about the contacts **before** it. They may be hits of a dead ball.
- Which bounce was the first real one can change that. Then each case is read by itself, with its own chance. Every hit of the other team after the
  stop is looked at, not only the first contact.
- It is not believed against the list. When the contacts after it go on as a rally across the net, the call stays open. With `eps1`, one
  answered hit opens it only in part: a false `t_stop` (3%) stands against two knocks that look like an exchange (`eps1`). Two answers open it in full.
- With no `t_stop_s`, or one of 0 or less, it is not used, and `missing` says so (also on a `sure` call). A `t_stop` or `t_stop_s` that is no
  number is broken input: the call is not `sure`.

### Broken input

These do not stop the rules: a contact with no `kind`, a `conf` that is no number from 0 to 1, a `vz_out` that is no finite number, a `kind_probs` with a
value that is no number from 0 up, an `eps` that is no number from 0 to 1, and two contacts of one kind at one time, also when another item of that time
lies between them. The call is then never `sure`, and `missing` names the contact or the value. A broken `conf` counts as 0.5. A broken value in
`kind_probs` is left out.

### Reading on after an end that was seen

When the contacts after a supposed end show a rally that goes on, that end was an error, as far as those contacts are real. That share of the end
becomes unknown, and the walk reads what is still live to the last contact. **This can turn a call.** It takes weight from the team that won by the
false end, and the walk may find the true end later, for the other team. It cannot make weight for a team by itself, and a weak
contact (0.50) counts only as far as it is real. It cannot see an end that the list lacks, and one knock after a double bounce does not contradict that end.

### What stays open by design

One wrong contact must not make a confident wrong call, whatever `conf` the finder states for it. So where the outcome turns
if one stated contact of the ending is wrong, 3% (`ONE_CONTACT_DOUBT`, a guess) stays on that, and the call is not `sure`.
The outcome is the winner, a let, a first-serve fault, or "unknown", so this also guards a let and a fault. The 3% goes to
the team that would win then, or to "unknown". A contact with no stated doubt (typed by hand) is taken as a fact. `missing`
names the reason.

**So a list whose contacts all carry a stated doubt should never be `sure`**, at any `conf`: every ending rests on its last hit,
and if that one hit is not real, nothing is known. This is a design rule and not a proof: the first version of the bounce train
broke it. No list of the attack suite breaks it now (counted over its 4,744 such lists). What a finder gives are soft chances for `decode.py`. A `sure` call needs a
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
- A `t_stop` that is too early can still be wrong when one hit comes more than 2.5 s after the first bounce, because a knock then looks the same.
  On point 93 of the development film this gives a sure and wrong call, when the stop lies 0.85 to 1.95 s before the event and
  every contact and gap is stated as certain.
- **A missing last hit can still turn the call.** `eps1` cannot see it: the last exchange in the list is then an earlier one. When a player
  volleys the ball into the own wall and that hit is missing, the list looks like a ball hit straight into the wall. The wrong team then
  gets up to 0.94 at the present caps, and up to 0.98 when the finder states every contact as certain. When the wall contact has no
  height, a missing hit that sends the ball off the wall gives up to 0.965 and 0.985. In the same way a missing wall contact
  before a row of bounces gives the wrong team up to 0.96 and 0.985. In these tests no such call is `sure`. A false statement that a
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
  walk reads to the last contact. For that, a reason counts however little of the list it holds. This can turn a call (see "Reading on
  after an end that was seen"). One knock after a double bounce does not contradict it.
- One hit across the net after an end on the hitter's own floor opens the whole call (`_has_rally_continuation`): this is too careful, and it can
  cost right calls. It needs labels of the knocks of a dead ball before it changes.

Note: the 19 lists in `owner_verdict_cases.json` were typed by hand from the owner's words and do not test the film.

```bash
~/kicksmash/venv/bin/python scripts/score/test_point_rules.py            # rules, uncertainty, gaps, forgetting, the end of a point, t_stop, 20k property test, 19 cases
~/kicksmash/venv/bin/python scripts/score/test_point_attacks.py          # one wrong or missing contact in a list: no confident wrong call; soft calls (about 8 minutes)
~/kicksmash/venv/bin/python scripts/score/test_point_attacks.py table    # the counts for each class of attack
~/kicksmash/venv/bin/python scripts/score/test_from_finder.py            # the adapter from_finder.py
```

