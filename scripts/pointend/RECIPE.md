# Step 5: the point-end reader (recipe from match2, set 3)

The model answers three questions from 4K crops at real pixels. `scripts/highlights/point_end.py` (`decide`) applies the
padel rules. The film, the frames and the truth file stay on the Mac and on the store. This folder has only code, the
answers (team letters and court sides, no names) and this recipe.

## Result (one score on the held-out points)

| set | right | wrong | unsure | right % |
|---|---|---|---|---|
| development, points 1-30 (point 11 excluded) | 18 | 10 | 1 | 62 |
| held out, points 31-44 (scored once) | 10 | 4 | 0 | 71 |

- Held out, by sureness: high 1/1, medium 4/4, low 5/9. All 4 wrong answers were marked "low".
- Held out, Q1 (team that hit last) against the notes: 10 right, 4 wrong (34, 35, 36, 41).
- Held out, Q1 and Q2 both right against the notes: 7 of 14.
- Run `python pe_score.py` (needs `PE_HOME` with `pe/key.json`) for the per-point table.

## The three questions (exact text)

1. "Which team hit the ball last: the near pair or the far pair?" (the answer is a side; the key maps it to A or B
   from the serve end).
2. "After that hit, what did the ball touch first: the net, the glass or fence (before a bounce in the other half),
   the floor outside the court, the floor of the other half, or a player of the other team?"
3. "If it bounced in the other half: did the other team play it back before its second bounce?"

## Picture sizes (say which limit)

- Development on the Mac (Claude Code viewer): the viewer shrinks a picture over about 1568 px on its long side. Keep
  each sheet at or below 1536 px: 2 columns of 768x432 (6 tiles), 2 columns of 640x360 (8 tiles), or 1 column of
  1536x480 (3 strips). Every tile is a real-pixel crop of the 4K frame, never shrunk.
- Production (API): up to 2576 px on the long edge and 3.75 MP without shrinking (comment 17). A 2560x1440 sheet holds
  4x4 tiles of 640x360 or 3x3 tiles of 768x432 (1 column of 2560x480 strips: 3 strips).
- Orientation only (never for a decision): `pe_scan.py` (640x360 shrunk, 0.3 s steps over 3.3 s) and `pe_wide.py`
  (960x540 shrunk).

## Procedure per point

1. `pe_ends.py <n>`: the flights of the last 6 s (hitter end, bounce half). flight.json is noisy; use it to place crops.
2. `pe_scan.py` over [dead_t - 3, dead_t + 1] at 0.3 s. `dead_t` is a person's time and often 1-4 s late: treat it
   as "the point is over by then". Find the last real shot: the players stop and relax 0.3-1 s after it.
3. Real-pixel crops (`pe_sheet.py`) at these moments:
   - the last hit: 768x432 around the hitter, 0.3 s before to 0.1 s after, every 3-6 frames;
   - the ball's whole path from the net to the end, placed with flight.json `to`;
   - at the net: 640x360 or 768x432 around the net foot (4K y 902-930), every 4-6 frames for 0.5 s;
   - a lob to the far back: 640x360 at the far back glass foot (4K y about 700), every 2-4 frames for 0.5 s;
   - a far shot to the near end: 768x432 floor crops along its path, every 3-4 frames, down to the frame bottom.
4. Answer, then check the reaction (step 2 frames): it confirms or rejects the answer.

## Rules learnt (each one fixed a wrong answer)

1. The camera stands behind the near back glass. A far shot that grows fast and leaves the frame at the bottom with no
   bounce in the near half went into the near back glass: wall_direct; a near touch after it does not count.
2. A far ball that reaches the near glass usually bounced first. Say wall_direct only when floor crops along the whole
   path show no ball on the floor. Use the flight.json bounce when it is set.
3. A hitter and a bounce in the same half (flight.json) = the ball went into the net.
4. Net side: a ball in the air always shows above its ground point. A ball 60 px or more below the net foot line
   (measured in the same crop) is on the near side. A margin of 20 px or less cannot tell the side: follow the ball
   after the bounce and watch who swings.
5. A ball seen in front of the side mesh is not proof of a fence touch or of out: it can fly along the side in the air.
   Say so only when the ball changes direction at the fence or is seen beyond it.
6. A net player whose racket meets the ball, after which the ball drops at his feet, volleyed into the net.
7. Reactions: a far player who makes no swing and at once raises a free hand = out. A high-five or a raised fist = that
   pair won. A player who catches the ball in the hand = the point was already over.
8. A still ball in a corner or at the net foot is a loose ball. Follow the moving ball.
9. The bounce points of flight.json on slow balls are noise: do not call a second bounce from them.

## Where it still fails

- Glass-first against floor-first at the far back glass, and out against in along the side fences (5 of 14 wrong
  answers in development, 2 of 4 in the held-out set).
- Which side of the net a ball fell on when it drops steeply at the net foot (points 12, 36, 40).
- "low" sureness is a real signal: a production reader should answer "unsure" there, or cut a second, denser crop set.

## Cost and time

- About 3 to 6 sheets per point, 8 to 12 minutes per point with the model in the loop on this Mac.
- Production: one request per sheet; a 2560x1440 PNG of real pixels is 4-5 MB.

## Possible truth errors for the owner to check

Points 21, 25 and 41: the note and the recorded winner give different teams. In point 41 my answer agrees with the
winner; in points 21 and 25 it agrees with the note on the outcome of the last shot.
