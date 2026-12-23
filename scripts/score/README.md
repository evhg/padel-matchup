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

It returns `ended`, `p_ended`, `reason` (`net`, `out`, `own_floor`, `glass_or_fence_before_floor`, `two_bounces`,
`not_returned`, `body`, `serve_fault`, `let`, `unknown`), `p_win` for teams `A` and `B`, `sure` (ball-proven
probability >= 0.99), `evidence`, `missing`, and `decode_obs` (ready for `decode.decode()`). Live `unseen` gaps pull
probabilities toward 0.5, weak evidence nudges only what the ball leaves open (never overturning a ball call or making
one sure, and partner racket taps move nothing), and `change_of_ends` / `new_server` move `p_ended` only.

Note: the 19 lists in `owner_verdict_cases.json` were typed by hand from the owner's words and do not test the film.

```bash
~/kicksmash/venv/bin/python scripts/score/test_point_rules.py            # rules, uncertainty, gaps, 20k property test, 19 cases
```

