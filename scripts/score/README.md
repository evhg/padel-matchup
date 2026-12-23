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
coordinates, per-axis standard deviations, and existence confidence), post-contact tracking (`followed_for`,
`played_on`, `ball_left_picture`), and optional weak evidence (`behaviour`, `change_of_ends`, `new_server`),
`evaluate_point(point)` propagates uncertainty through the padel serve and rally rules.

It returns `ended`, `p_ended`, `reason` (`net`, `out`, `glass_or_fence_before_floor`, `two_bounces`, `not_returned`,
`body`, `serve_fault`, `let`, `unknown`), `p_win` for teams `A` and `B`, `sure` (ball-only probability >= 0.99),
`evidence`, `missing` (what prevented a sure call), and `decode_obs` (ready to pass straight into `decode.decode()`).
Live `unseen` gaps always pull probabilities toward 0.5, weak evidence can only nudge what the ball leaves open (never
overturn a ball call or create a sure call, and partner racket taps move nothing), and `change_of_ends` / `new_server`
confirm that a game ended without shifting who won.

```bash
~/kicksmash/venv/bin/python scripts/score/test_point_rules.py            # rules, uncertainty, gaps, property test, 19 points
```

