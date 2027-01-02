# Match highlights from one video

These scripts made the first two highlight reels (the match of 13 November 2026, 94 minutes, one phone on
the back glass). They run on a machine with the full video: Python 3.11, ffmpeg, four processors, no graphics
card. Nothing here is part of the app. Nothing here runs on Vercel.

The video of a match is personal data. Keep it on the machine that makes the reel. Do not commit a video,
a frame or a `match.json`.

## What it does

1. **Sound** finds the rallies. `audio.js` runs the sound core of `public/lab/rally-finder.html` on the
   sound track.
2. **One frame a second** of the whole match is the evidence for who is who. `run_det.py` finds people
   (YOLOX), `cands.py` keeps the people on the court, `feat2.py` reads the pose and the colours of the
   clothes, `feat.py`, `feat3.py` and `feat4.py` add what a person looks like.
3. **`ident.py`** makes exactly four players, two pairs, and the ends over time. **`farmodel.py`** learns
   the far end by itself (see the lessons).
4. **`plan.py`** selects the points: the best by sound, the longest rally, the same number for each pair
   at the camera end. With `WINNERS=<winners.json>` it gives each pair the same number of points that the
   pair WON, and `build.py` names the winner after the last shot of each clip.
5. **`track.py`** follows the players through each selected clip and gives a name to each from all the
   sightings together. **`shots.py`** finds whose hand moved at a shot.
6. **`faces.py`** finds the largest sharp front faces of each player (for the names). **`portrait.py`** (the
   fast reel) chooses the portrait of each player for the opening: a flattering face, see "The portrait".
   **`versus.py`** makes the opening of the plain reel from them (the reel with the look has `fight_card.py`): the two teams, "VS", the score, "GAME ON", with sound made
   from numbers and an offline voice.
7. **`build.py`** writes the segments and **`render.py`** draws them (`gfx.py`): the opening, name tags, a
   shot counter, the long rally at six times the speed, one slow replay for each player, the numbers of the
   match. `TALL=1` makes the vertical reel.
8. A slow replay gets more detail: **`sr.py`** (an upscale model) at half strength, never on a head. Its pictures are
   those of the film, and none is made up ("A slow part shows real pictures only", below).
9. **`hdr.py`** turns an HDR recording (most phones) into normal video before anything is drawn. **`reel_colour.py`** gives each clip its own
   colours and takes away the orange haze of a low sun, see "The colours of a clip".
10. **`rally_shots.sh`** checks the shots of each selected rally: **`ball.py`** finds small yellow things that
    move, **`balllink.py`** joins them into flights (a flight follows one parabola; a longer way that does not, such as a
    lob that comes towards the camera, is cut in two where two parabolas fit best, and each half must pass every test of
    a flight; when both do, the ball flew on and neither lies on a player, it stays one flight; a half that fails is not cut again; it takes only places that no flight has, and it is kept apart,
    in `flights_for_replay`, where `cut` says at which end of a half the path was cut: only the slow replay on the ball reads it, for its choice and for its window (`ball_for_replay` of `fast_points.py`), and never
    the replay with a name; `python3 test_balllink.py`), **`shotseq.py`** says of each sound what is sure: a
    shot of a pair (the ball at a racket with a moving arm), not of this ball (the ball flies on through
    that moment), or unknown. It also lists the periods with no ball in flight. `build.py` with
    `SHOTS=<folder>` ends a rally where the ball stops flying near the end of its sounds, leaves the sounds
    that are not of this ball out of the counter, and takes replays only from sure shots.

`serve.py` finds the serving pair, the server and the side of each point. `score_decode.py` is the rules
engine: the most probable score history for weak guesses of who won each point, and a simulation of how much
the rules repair. `score_log.py` turns a log of every point into the score before and after each point and
checks it against the rules and the final score; `scorebox.py` draws that score on a finished reel.
`stats.py` gives the numbers of a count (games in a row, breaks, games at 40-40, points won on serve) and the winners
that the count forces; `honest.py` says, tier by tier, what a reel may claim (sets, games, a point score, a winner
line). `winner.py` guesses the winner of each point with no person. `python3 test_stats.py` and
`python3 test_winner.py` are their checks (plain asserts; the gate does not run Python).
`reel_points.py` builds a reel from points that are already described (serve, dead moment, winner, reaction,
replay, heard words, a measured number over a head); `review.py` makes a line-call review; `cheers.py` adds the
sound of an audience.
`cand_points.py` lists the best points and makes a sheet of frames of each end, for a person to say who won.
`label_page.py` makes one page from those clips: a tap for the pair that won each point, and one line to copy.
`winners.py` turns that line into `winners.json` for `plan.py`.
`hear_voice.py` finds where people speak; `hear_calls2.py` and `scribe.py` (a paid service) listen for scores.
`hear.py` and `hear_calls.py` are the ears: speech recognition (faster-whisper) on a file or on the seconds
before each point. `balldbg.py` and `ballstrip.py` draw what
the ball finder saw.

`join_parts.py` puts the drawn parts of a reel in one file. The sound of each part starts with its own picture. (A plain copy put
the sound 0.03 s later with each part: 0.26 s late at the eighth clip of the reel of 25 December 2026.) A part with no sound gets silence as long as
the part, and a sound that starts later than its picture keeps that distance.

Two small recorders on the fence of the court (one in each half) give clean sound. `tx_first.py` lines the two
recordings up and measures their levels; `tx_tdoa.py` says for each sharp sound which recorder heard it first;
`tx_listen.py` writes down the speech; `tx_compare.py` and `tx_score.py` compare ways to do that;
`speech_check_page.py` makes a page where a person says if the text is right.

`peek.py`, `dbg.py` and `dbgfar.py` put frames on one sheet. Use them: see the last lesson.

## Run it

`HL_HOME` is a work folder with `models/`, `fonts/` (Barlow Condensed) and `match/` (the video is
`match/match.mov`). The models are YOLOX-s (release 0.1.1rc0 of the YOLOX project), RTMPose-m body7
(through the `rtmlib` package) and DINOv2-small as ONNX. All three have the Apache 2.0 licence. The second
reel added `realesr-general-x4v3.pth` (Real-ESRGAN, BSD), `yunet.onnx` (the OpenCV face detector, MIT) and
`u2net_human_seg` (through the `rembg` package). The Python packages are numpy, opencv-python-headless,
onnxruntime, scikit-learn, pillow, scipy, rtmlib, torch (processor build), rembg, kokoro-onnx,
soundfile and faster-whisper.

The voice is Kokoro (`models/kokoro/kokoro-v1.0.onnx` and `voices-v1.0.bin`, Apache 2.0: commercial use
is permitted), 54 voices, `VOICE_NAME` selects one (`am_onyx` is the announcer of every reel). Without those files
the opening has no speech. There is no second voice.
`VOICE_DIR` and `VOICE_PREFIX` give `versus.py` four lines made before by another voice service.

```bash
export HL_HOME=/path/to/work; H=/path/to/repo/scripts/highlights
bash $H/run_all.sh A      # frames, sound, people, who is who, portraits, plan
# look at match/ident-near.jpg and match/ident-far.jpg, then write match/match.json
bash $H/run_all.sh B      # follow the clips, the opening, both reels, the files in out/
```

`run_all.sh` has each command, and writes the wall time of each step to `match/timings.tsv`.

What a second match added, each as its own tool until `run_all.sh` takes it in:

- `match/court.json`: the court lines of this camera place (see `court.py`). Draw them on two frames first.
- `tx_first.py`, `tx_phone.py`, `tx_mix.py`: two recorders on the fence, lined up with the phone, mixed into one
  sound track. Put that track into the working copy and the reel has the hits and the voices.
- `GRADE=glass` for a camera behind the glass; `CUTOUT=birefnet-general-lite` for clean portraits; `SAYS=<file>`
  for what a player said; `START=<seconds>` when a person knows the start of the match.
- `gallery.py`: the names of the four players from face templates of players who agreed, so nobody is asked
  "who is who" unless two or more of the four are new. The gallery is a file of the work folder.
- `label_clips.py`, `label_page.py`, `context_page.py`: clips and a page for the people who build the
  detector. Never for a player: the score is automatic.
- `look_guard.py`: takes a name away from a stretch of a track that looks like the partner (pure; `track.py` uses it on an exact court).
- `player_tracks.py`: the box, court place, name and state (seen, partly, unsure, out, gap) of each of the four players in a wide 4K rally clip, 15 times a second, with a `measure` against a truth set (tests: `test_player_tracks.py`).
- `hits.py`: the hits of one point (an entry of `reel/points-v1.json`) from the swing of the wrists, the sound and the order of play: time, hitter (1-4), `sure` or `unsure` with `alt`, and the serve; `measure` against a truth set and `sheet` of 4K crops (tests: `test_hits.py`).
- `tallpan.py`, `tallpan_render.py`: the tall (9:16) window for one point of `reel/points-v1.json`, frame by frame, from the player tracks and the hits file (no ball detector, no pose; presets `calm` and `follow` with hard limits on speed, acceleration and turns; `--width` 1840 for layout B, 1778 for layout C), `measure` against truth hits over the stroke, two baselines, a trade table, a plot, and the B and C previews cut by ffmpeg with a check of the finished video against the plan: motion, place and frames (tests: `test_tallpan.py`).
- `ball_exact.py`: the ball in each frame of a film to about one pixel, and its contacts (floor, racket, glass, fence, net) with a time, a place, an error size, the chance of each kind and `link_p`; no neural net. Picture size, frame times and light curve come from the film, the ball's colour too (`--ball Y,U,V` skips that step), and the camera of the court file may stand anywhere. `--spans` for rallies only, about 15 seconds of work for each second of 4K film (one process, on a Mac that did other work too), 1.5 GB. The film is read in short windows: a lock before ffmpeg (`--ffmpeg "lock.sh ffmpeg"`) is free while it computes.
  - `conf` of a place was fitted and checked on hand-labelled places of three films (three courts, all 4K, 60 frames a second, HLG). Another kind of film (other frame rates, 1080p, SDR, another ball colour, a high camera or one at the side) was only tested with drawn pictures and is outside that check. A ball outside the walls and a thing that moves with a hand are left out; where these tests cannot be made, and where the ball's colour is a guess, `conf` stays low.
  - `how`: `bridged` is a place that the flight gave for a gap of one or two frames; `held` is the ball in a hand. All other places were measured in the picture.
  - For "was a contact missed?" read `link_p` only. It already has the price of each gap. When it is empty, `link_why` says why. `unseen` lists the times without a measured place, for display and diagnosis. `link_p` rests on trials with guesses in them: 3 % of racket contacts only graze the ball (this one counts most), how the fence gives the ball back, how well the court camera and the walls are known when the court file does not say it, and a cap of .98 where no trial was. How often a racket, a glass or the net is hit comes from one film (IMG_7826).
  - A contact can still be invented: none in 52 seconds of two films, and two in 20 seconds of IMG_7679, both between points with a ball in a hand. (The version before had one more there, in a live rally, on the ball of a spectator.) All these films are development films now, IMG_7679 too: none of them says how good the finder is on a new film. `conf` of a contact is the chance that it is there. `gain` and `dv_sigma` show the evidence; `dv_err` is the error of `dv` along its own direction, and along the line of sight that can be more than `dv` for a true hit. `tape` says that the contact was tested once more because the ball stood before the white tape of the net.
  - Without `--players` a racket contact is held against its height and the size of the change only, not against who stands there.
  - Weak: a small pale ball that hangs before a pale board; a racket hit behind the hitter's body (then `link_p` is low or empty); a ball under about 3 px (the far court of a 720p film); the place of the ball at the net band. A ball that a person holds far from any flight is not always marked `held`, and a ball that somebody carries or throws inside the court counts as the ball: do not use places between the points. A ball behind the glass that hardly moves is left out, unless the ball of the court goes there.
- `ball_flight.py`: the geometry under it, no picture: flights with gravity and drag, what was touched, `link_p` (held against 80,000 trials with contacts put into real and drawn flights), and the walls of a usual court (`LAYOUT`; a court file can carry its own `layout`). Tests of both: `test_ball_exact.py` (drawn films; needs numpy, OpenCV and ffmpeg, so CI does not run it).

`match.json` has the venue, the date, the score, the four names, the two pairs and, when the players have
them, `team_a` and `team_b`. Look at the two contact sheets of `ident.py` to give each of the four groups
its name. In the app, the match page knows the names.

## How long it takes

One run with a clock on every step (16 November 2026, four processors, no graphics card, a 94-minute video
of 7.4 GB at 1080p and 30 frames a second, a reel of 2 minutes 21 seconds):

| Step | Seconds |
| --- | ---: |
| Download from Google Drive | 319 |
| One frame a second (5,258 pictures) and their times | 514 |
| Sound: extract, find the rallies | 36 |
| Find people in each picture | 2,159 |
| Pose and colours | 337 |
| What a person looks like (four passes) | 1,187 |
| Who is who, the far end, portraits, plan | 36 |
| Follow the players through six clips | 629 |
| The opening, both layouts | 62 |
| The wide reel (four slow replays: about 48 minutes of it) | 3,133 |
| The vertical reel (replays from the cache) | 116 |
| The two final files | 226 |
| **All** | **8,755** (2 hours 26 minutes) |

Two steps are 60% of the time: people in each picture, and the upscale of the four slow replays.

## The fast reel, with no person (`modal/fastreel.py`)

A player's fast-reel clips arrive on the store; `assemble` in `modal/serve.py` joins them and tells Kicksmash, and
Kicksmash's answer carries the start request (the matches, their players and team names, the score, the track).
`make` then runs on Modal machines only, and reports each step to Kicksmash (`/api/admin/match-reel`):

| Step | What runs | Machines | Seconds (24 November 2026, 195 s of clips) |
| --- | --- | --- | ---: |
| clips | `fast_reel.py`'s detector; ten pieces of the clean file, each decoded from the start | 1 + 10, 8 processors | 332 |
| players | `run_det.py` (4 at once), `cands.py`, `feat2.py`, `feat.py`, `who.py` | 1, 16 processors | 147 (377 on a cold machine) |
| follow | `track.py`, one machine for each clip; beside it `portrait.py` (about 35 s), then the four openings (`versus.py`) | 8 + 1 + 4 | 322 |
| replays, opening | `fast_points.py`, `reel_points.py ... plan`, then `render.py` for each of 30 parts | 30, 8 processors | 140 |
| music, finish | `reel_points.py`, `cheers.py`, the level, `music.py`, 1080p; both layouts at once | 2 | 169 |
| **All** | | | **1,117** (19 minutes; the first run, with cold machines: 1,391) |

The machines of one run held about 34,000 processor-seconds and 57,000 GiB-seconds: about $0.45 and $0.13 at Modal's
list prices ($0.0000131 a processor-second, $0.00000222 a GiB-second), so under $1 for a fast reel with the starts of
the machines. No step needs a graphics card: the slowest ones are the HDR curve and the follower, and both split.

Run it as a test (it writes under the request's `out` folder and prints each progress line instead of posting it):

```bash
modal run --detach scripts/highlights/modal/fastreel.py --request req.json --dry
```

`--detach`: the job goes on when the computer that started it sleeps or loses the network.

What it needs on the store: `assets/models/` (yolox_s, rtmpose-m, dinov2_small, yunet, sface, kokoro,
`u2net/birefnet-general-lite`), `assets/fonts/`, `assets/cheers/`, `assets/endcard/feedback.png`, the tracks
`assets/kicksmash-music-*.mp3` / `.m4a` and 10 s previews `assets/preview-*.m4a` (fetched onto the store via
`modal/epidemic.py`), `gallery/faces.json` (the face templates, gallery.py) and `courts/<place>.json` (the
court lines of the camera place, court.py). The player's choices are `uploads/<token>/choices.json`. Never in the
repository: a video, a frame, a face picture, a gallery, a court file of a real place, a `match.json`.

### A free rehearsal of its machines (`modal/rehearse.sh`, 26 December 2026)

`bash rehearse.sh` on a clean Ubuntu 24.04 (x86-64) does what the images of the job do, with no Modal, no secret and no film of a match. It ends
with one line: `REHEARSAL OK`, `REHEARSAL OK (skipped: <what>)` or `REHEARSAL FAILED: <what>`. Its log has no home folder, so it can be public.

1. It installs the apt packages and the pip layers of the images. `rehearse.py` reads them from `fastreel.py`, so the list has no second place.
   OpenCV without its contrib modules is a failure. Then each image gets its own Python from its own pip list, and imports there what its functions
   import (`needs`): a module that only another image has is found here (`REHEARSE_IMAGES=0` leaves this out).
2. It asks this ffmpeg for each filter with its options, each encoder and each option that the job's files name. That list comes from the code too.
3. It makes a 4K HLG film of a made-up court and a tone. The job's own functions cut it in software, join it, give each clip its own grade, make the
   opening, draw the parts of the tall reel and finish it with `look_mix.py` and `look_checks.py` (`film_stretch`, `film_join`, `opening`, `render_part`, `finish_layout`, `poster`).
4. It runs every test of this folder but one, which needs the video chip of a Mac (`LEFT_OUT`; the log names it). `REHEARSE_MODEL=1` also loads the open man/woman model from the net, and then without the net.

`--local` does steps 2 to 4 with the Python and the ffmpeg of this computer (`REHEARSE_CORES`: the tests at the same time, 2). It does not show the
volume, the time limits, the other models or a real film: only a run on Modal does. Tests: `modal/test_rehearse.py`.

### A reel with no sure names (24 December 2026)

The job never waits for a person. A name under 90% (`SURE` in `who.py`) is left out: no name is better than a wrong name.
`who.py` works out three shares from the same scores of all the ways to give the names: how sure each name is, how sure the
team of each player is (`team_shares`; two partners can look alike while their team is sure), and, for an upload with more
than one match, how sure the match of each clip is (`match_shares`). All three have the same limit.

What the files say when a name is not sure (when all names, and the match of each clip, are sure, they have no new key):

- `who.json`: `"state": "names"` as before, with `"goes_on": true`, and for each track `"sure"` and `"team_confidence"` (one number for each match).
- `match-<m>.json`: `"names"` is `""` for each player who is not sure, and `"team"` has no entry for a player whose team is not
  sure. `"roster"` has the full names and teams, only for text that points at nobody in the picture. A player's number
  (`"0"` to `"3"`) then only keeps one person apart from the others.
- `clips.json`: `"no_name"`, the players with no name, and `"match_sure": false` for a clip whose match is not sure. This is
  checked for every upload with more than one match, also when all four names are sure: a clip whose near pair are partners
  in two of the matches is of neither for sure.
- `names.json` and `face-<track>.jpg` in `reels/<upload token>/`: the question, as before. Nobody has to answer it. A
  player can still answer on the reel host, `POST /u/<upload token>/names` (`serve.py`), and `resume` makes the reel again with the names.
  A run with the same input keeps the work of the run before, until there is an answer or a newer `gallery/faces.json` (the
  same file time counts as newer), or the request says `ask_names`.

What each reader does with it:

| Reader | A name is not sure | The team is not sure |
| --- | --- | --- |
| rally times, ball, tracks (`fast_points.py`, `track.py`) | no change: they use the near pair, not the names | no change |
| which rallies get a slow look (`fast_points.py`) | no change | no change: the two pairs take turns, whichever team each one is |
| name over a player (`render.py`) | no name | no change |
| slow look and close look (`reel_points.py`) | they stay, with no name | they stay |
| opening (`versus.py`): titles, voice, name plates | they stay: the text of the match | they stay |
| opening: a face | no face: a face always has its own name under it | no face |
| portraits (`portrait.py`) | made for each player number, and not used | made, and not used |
| the two teams and the score under the picture, "wins the point", the score box, the end card | they stay: they come from the match and the score, not from a face | they stay |
| the tall picture that keeps the server in view (`"serving_team"`) | no change | left out: the window follows play without it |
| tiles of one player: fastest hit, serve points won, distance, sprint, time at a place (`score_bridge.py`) | no tile for this player, also when another file has the full name and the match only the first name (of two players with one first name, both are out). A "most" tile, or the fastest hit, also goes when this player can have it or shows the same number | as with the name: a sure name has a sure team |
| how two names are compared (`honest.name_words`) | no accent, small letters, and a new word at each sign that is not a letter or a digit: "José-Luis" is "jose luis" | the same |
| tiles of a pair or of the match | they stay | they stay: they come from the score |
| a key's shot or reaction by name (`key-points.json`) | left out when that name is not sure | no change |
| pulse of the watch | stays: the upload says whose watch it is | stays |
| the match page | "Some players' names": the code `far_names_unsure` | the same |

When the match of a clip is not sure (`"match_sure": false`), the clip has no pairs and no score under it, no score box
(`scorebox.py`; nor has its replay), no "wins the point", "Point 3" and not "Match two", and no opening of a later match comes before it. A sure name stays over its player, in
grey: the colour of a pair (`gfx.of_team`) is only for a pair that is known.

**An upload with more than one match.** The score engine counts one score, for one pair of pairs. So a score box, "wins the point"
and a set point are only for the clips of the match that this count is of (`score_bridge.own_match_score`): the pairs of the
count are the pairs of just one match, and its final score is the score of that match. A count of the whole film (the scores of
all matches, one after the other) is used for the first match only, up to its last set. `score-sets.json` says the match
(`"match"`), and `honest.own_score` asks each clip. The card of numbers is there only when every point of the reel is of that
match. When nobody can say which match the count is of (also a match and its rematch), the reel has no score at all.

**The names in the score box of a count from the film alone** (`"score_count": true`, `match/score-count.json`). Such a count knows no player: it
says for each of its two rows only if that pair stands at the near or at the far end. The identity step knows the near pair of each clip
(`who.json`, `near_pairs`). `score_bridge.teams_of_rows` puts the two together: a clip says which team a row is when both of its near players are sure and
are partners. A team keeps its row in the whole reel, also after a change of ends. The name is the title of the team in the request, or else the
first names of its two players ("Ana & Bo"), also when the title is only an emoji. Long names get smaller letters and then two lines, never initials (`gfx.fit_names`); the box is at most 420 px wide
(`scorebox.BOX_W`), the room that the titles of the clips leave free. The letters are never smaller than 16: what is too long for that
is cut, with "…" where its last word is cut. There is
**no box** when no clip says which team a row is (so a fast reel has none), when two clips do not agree, when `who.json` or `clips.json` cannot be read, or when the
request does not give two different names, does not give each player a team, or does not tell two players apart (one name, and no `id`). `reel.json` then says why in words: `"score": {"shown": false, ..., "no_box": "<why>"}`.
A clip with too many people on the court (`"crowd"`) proves nothing, but it can disagree. `scorebox.py` refuses a count that has no names of teams.

**The card with the score of the match** (30 December 2026) stands after the last rally (and after the card of numbers, when there is one) and before the end card. There are
two of them, and never both in one reel. `score_card.py` says what is on them and `cards.py` draws it.

- **The typed result** (the part `finalscore`) shows every set as it was typed, in each kind of reel: it needs no film and no count (`score_bridge.final_score_card`). The
  headline is "FINAL SCORE" only when the match is decided: every set is over, and one team won more of them. If not, it is "MATCH SCORE": as many sets for each team ("6-4
  3-6"), or a last set that is not over ("6-4 4-2", "4-6 1-1"), which has the mark "NOT FINISHED". "4-2", "5-3" and "5-4" alone can be a short set or a set that stopped: "MATCH
  SCORE", and no mark. The app stores each set of 0 to 30 games but 0-0 (`validateSets` in `src/lib/domain/scores.ts`) and only asks about an unusual one (`isUsualSet`);
  `honest.typed_score` has both rules: change both. No card, and a reason in `reel.json`: what the app does not store, "1-0" alone (who won, and no games), a set that no such
  match can have ("7-4"), an upload with more than one match (the reel is of all of them), a player with no team, and a word in the place of a name ("Team A").
- **"LAST SURE SCORE ON FILM"** (the part `lastscore`): there is no such result, and the count gives the score box. A film can stop before the match ends. The card shows the score
  at the last sure point of the count (`honest.last_score`, the same level as the box, `honest.COUNT_SURE`): the sets that ended, the set that was not finished, and the
  time of day of that point when the job knows when the film began. It does not say that this is the result. The games of a set that ended are there only when they follow
  from the count: one legal end, enough rallies for it, too few for a longer one, and no silence in which rallies can be missing (`honest.set_end`). If not, the card says only
  who won the set. No time of day when the start of the film is a day alone.

`reel.json` always says which: `"final_score": {"shown": true, "names", "sets", ...}` or `{"shown": false, "why": "<why>"}`, and `"last_score": {"shown": true, "from": "count", ...}` or
`{"shown": false, "from": ..., "why": "<why>"}`. `reel_qa.py` fails a reel with numbers that were not typed, with the card of a count beside a typed result, or whose card is not once just before the end
card. The part ends on a beat, so it is 4.5 s or a little more (`"to_beat"` in `look_plan.py`). `test_last_score.py` runs all of this on made-up people.

**Names in other alphabets in the score box**, of a count and of a typed score: a name that Barlow Condensed has no letters for is drawn in the first font of
`script_fonts.py` that has all of it, or word by word when no font has all its words. A sign that no font has (an emoji in a title), or an emoji
(U+FE0F after it) that the house font does not have, is left out, and the rest of the name is drawn (`script_fonts.box_name`), never the empty box of a
missing letter. When no font has a LETTER of a name, or the two names are empty or the same without such signs or when they are cut to the width of the
box, a count has no box, and `"no_box"` says why. A typed score always keeps its box: it leaves the letter out too.

**No face is better than a wrong face.** One track can hold pictures of two people (the test film of 24 December 2026: the
largest face of one sure player was the partner). So a sure name is not enough for a face in the opening. The sighting must be
sure of its own track (`conf` 0.9 and `margin` 2.3, the limits of `faces.py`; `who.py` now works them out before it looks for
faces). And the face must look like the player's other faces (SFace, 0.363 or more) and more so than like any other player's, by
more than 0.10 (`portrait_checks.own_face`; just 0.10 is not enough). One person can also be in two tracks. When the means of
two players' faces are one person (a cosine of 0.45 or more: on two real films two different players come to 0.384 at most, and
the two halves of one player's faces to 0.508 at least), neither has a face; when just one of the two names is sure, that player keeps it.
Two sure names are one person only from 0.60: on a third film two different players come to 0.460 (`portrait_checks.two_of_one`). `portrait.py` checks this on the 4K faces, where each moment counts once, and `who.py` on its own choice (`faces-chosen.json`,
marked `"own"`: `portrait.py` takes no choice without the mark).
A player with no such face has the name plate alone.

`"ask_names": true` in the start request is the way before this day: with a name that is not sure, the job stops at
"players" with `"waiting": "names"` in its progress, and `resume` goes on after the answer. It is off by default.
`test_names.py` runs all of this on made-up people.

### The public version: `share.mp4` (26 November 2026)

Each fast reel has three films in `reels/<token>/`: `tall.mp4` and `wide.mp4` for the match page, and `share.mp4`
for TikTok and the @kicksma.sh Instagram account. `reel.json` says `"share": true` when `share.mp4` is there; a
reel made before this change has no `share.mp4`, and the daily post skips it ("no public version").

What `share.mp4` holds, and why:

- **The tall layout without the end card.** The end card names Kicksmash and its address. TikTok's Content Sharing
  Guidelines forbid "any brand name, logo, watermark, other promotional branding, link or promotional text" on
  shared content.
- **No brand in the picture of any reel, ours or a club's.** `gfx.bug` draws nothing (the club and the date stay in
  the opening, where they are the match's own facts), `gfx.tall_base` has no
  "KICKSMA.SH" under the score, and the numbers cards (`gfx.stats_card`, `cards.stats_grid` and their tall forms)
  have no "kicksma.sh" foot. So the parts are drawn once, for all three films. `tall.mp4` and `wide.mp4` keep the
  end card: in the app, the brand lives there.
- **The match sound only.** No music track and no added crowd, whatever the player chose. No licence on record allows
  a public post of a track or of `assets/cheers/`: "bounce" came from MusicGen (CC BY-NC 4.0, no use that earns
  money), and the other files have no source recorded. The player keeps the chosen music and crowd in `tall.mp4`
  and `wide.mp4`.
- **The opening keeps its sound.** `versus.py` makes every effect from numbers (no sample), and its voice is Kokoro
  (Apache 2.0, commercial use permitted).

How it is made (`share.py`, called by `finish_layout` in `modal/fastreel.py`), with no part drawn again and no
picture encoded twice:

1. `share.body` counts the pictures of the parts before the end card (`list.txt` of `reel_points.py`; the end card is
   the last part, `NN-outro.mp4`).
2. The parts are the delivered 1080p picture already ("The drawing step makes the final part" below), and each part starts with
   a key frame, so the end card does too. Where the finish still makes the 1080p picture (a 4K master is asked for, or the
   parts are older), its encode of `tall.mp4` takes `share.key_args`: each picture once, at its own time, and the first picture
   of the end card as a key frame. Without `-fps_mode passthrough`, ffmpeg copies a picture at a small gap between
   two parts (the sound of a part is a little longer than its picture), and picture n of the encode is then not
   picture n of the join. So `tall.mp4` now has no such copied pictures.
3. `share.cut` copies the first n packets of `tall.mp4` as they are, and puts under them the sound of the join of the
   parts (the match, the slow match sound of the replays, the opening), cut at the same moment and set to -16 LUFS
   as the reel. It checks that the n packets are exactly the n first pictures; when they are not, it encodes those
   pictures once more from the join, and its line in the clock says "encoded" in place of "copied".

When `share.cut` fails, `tall.mp4` and `wide.mp4` still go out, and the clock has the reason. The extra work is one
pass of the sound and one copy: about 2 seconds on the tall machine.

Checked on 26 November 2026 here, with no Modal run: `finish_layout` itself (a stand-in for the `modal` module, made-up
parts, music and crowd on) gave a `share.mp4` whose pictures are the first 421 of `tall.mp4`, picture for picture
(frame checksums), whose last picture is the last of the clip and not the end card, with the opening's 440 Hz and
the match's 660 Hz in its sound and the 200 Hz "music" 57 dB down, and `instagram.py check` passed.

### The drawing step makes the final part (25 December 2026)

A picture of the fast reel was encoded three times: the drawn part, the pass of `scorebox.py` over the whole reel, and the
1080p copy. On a film of 188 seconds of clips the last two took 400 of the 445 seconds of the finish. Now `render.py` with
`FINAL=<points.json>` makes each part as it goes out, in one encode:

1. The picture is drawn at `SCALE` as before.
2. ffmpeg puts the corner on it at that size: the mark, the clock and the score box. The numbers come from
   `scorebox.part_corner`, which is the code of `scorebox.py`, with the time counted from the start of the part.
3. ffmpeg makes it 1080p with the filter that made the whole reel 1080p, and encodes it once (`FINAL_X264`).

`final_env` in `modal/fastreel.py` gives `render_part` and `finish_layout` the same words. The finish then copies pictures only:
the join, the level, the music. A final part has the comment "corner drawn" in its file:

- `scorebox.py` asks each part, the opening and the cards too. When every part has the comment, it copies the reel; when none has
  it, it draws the corner. It stops, with the names of the parts, when only some have it, when the parts have two sizes, and when a
  part is missing or cannot be read.
- `finish_layout` leaves its 1080p encode out only when every part has the comment. The copy moves each picture to the nearest place on the
  1001/30000 s grid, with the first one at 0 (`GRID`): a part starts where the sound of the part before it ends, which is a piece of a picture late.
- With `"master4k"` in the request (and a 4K scale) there are no final parts: they stay at full size with no corner, and the finish
  encodes as before. The faster bands and the light on the shown columns (below) are used there too.

A job that goes on after a break can find parts on the volume:

- `reel_points.py` draws a part again when it is not of the kind and the size that the run makes, or cannot be read. So a join never has two kinds.
- `finish_layout` looks at the parts first (`keeps_old`). All parts of the older way: a missing one is drawn the older way too, and
  the finish encodes as before. That is less work than all parts again on that one machine. One final part among them: all become final.
- `reel_points.py` removes the files of an earlier plan, and writes `list.txt`, before it gives the plan out (`plan`). The corner of a part
  depends on the parts before it, and `scorebox.part_corner` reads only the parts in that list.
- `render.py` writes `<part>.<process>.part.mp4` and moves it to its place when ffmpeg ended well and the file has the pictures of
  its plan. A drawing that fails leaves the part that was there, or nothing.

`local_finish.py` does not set `FINAL`. Its chain is as it was, with the faster bands.

The bands of the vertical reel are blurred on a picture of a quarter of the design size (`band` in `render.py`), for every
caller. At `SCALE=1.5` one tall picture took 257 ms on its stage, 245 of them in the blur; now it takes 12 ms. The light of
`exposure.py` is changed only on the columns that the vertical window shows (33 ms, now 19). Checks: `test_finalpart.py`, and
`test_finish_reel.py`: a made-up reel with every kind of part through the real `finish_layout`, and jobs that go on after a break.

### The look of the automatic reel (`look_plan.py`, 25 December 2026)

The job puts the look of the best hand-made reel on every automatic reel, as far as it needs no new data. The parts are:

| Part of the look | File | Rule |
| --- | --- | --- |
| Opening with the players | `fight_card.py` | Four real names and at least one portrait: 16 beats. The day, the place and the date, then the players one by one as cut-outs, each on a beat with the name, VS, all four, GAME ON. Without four sure names, but with four sure portraits in two sure pairs: the same card without a name (`NAMES=0`, below). Wide: a pair side by side. Tall: one above the other, with every face and every name plate between the rows 250 and 1570 of 1920 (`SAFE`), because a phone puts its own words over the rest. It ends in its own zoom and flash, straight into the first rally: no wipe there. A player without a portrait has the racket of the side in the same place |
| Its portraits | `portrait_search.py` | The best picture of each player in the whole film, not only in the clips: only faces that are surely the player's, then cut out |
| Three hits before the opening | `opening_shots.py` | Only before the opening with the players. Six beats: three hard overheads of the clips of the first match, each contact on a beat with a flash and a shake. Fewer than three sure hits: the opening starts with its title |
| Opening without portraits | `fight_open.py` | 16 beats: the day and the hour, the place, the pairs, GAME ON. VS stands between two named pairs, the ball between two pairs without names. A match with no names shows no name and no stand-in |
| Best rally last | `look_plan.order`, `look_place.light` | The longest rally with `sure` of 0.65 or more closes the reel as the FINAL ROUND, when the light allows it. The rest stays in film order |
| Cuts on the beat | `look_plan.lay` | Each serve and each cut is on a beat, at most half a picture from it. Only the film before the serve and after the dead ball moves |
| Music | `look_music.py` | The first drop is on the first serve, and the second drop is on the serve of the final round. A short track goes round on its beats. A track with no beat plays from its start |
| Round titles and wipes | `look_draw.py`, `look_place.py` | Overlays in the one encode of `render.py`. A part keeps its count of pictures. On its way in and out a title is seen only in its lane (`look_place.lane`): up to the next text at each side, never over the clock, the score box or a name. A title has no fixed place: it goes where no player and not the ball is, and it always fits the picture |
| Announcer, effects, level | `look_mix.py` | Kokoro `am_onyx`; -14 LUFS; every sound at the speed that it was made at. It takes the place of the level step and of `music.py` |
| Check of the finished reel | `look_checks.py` | Each check has its own name and verdict in `reel.json` (`"checks"`) and in the log: pass, fail, or not judged with the reason. There is no overall answer. The `qa_` ones come from `reel_qa.py`; its checks that read the ball, and its overall `ok`, are not used. `"not_judged"` lists, for each layout, the names that could not be judged. `"play"` has the numbers behind `qa_play`, also when it passes: the hits of a player outside the film, which no window can show (`outside_film`), the hits that are heard and not judged (`heard_not_judged`) and the longest stretch where nothing is known (`longest_unknown`: clip, length, time). Only a film that cannot be decoded, or has no picture, no sound or no length, stops the job |

`look_of` in `modal/fastreel.py` writes `match/look.json`. `reel_points.py` lays the plan when that file is there; without it the reel has the older plain
cuts, and so do the hand-made reels. `local_finish.py` lays its own music, so it does not use a `match/look.json` at all (`LOOK=0`). `<work>/look.json` is the
plan of one layout: each cut before and after the move, and its distance to the beat. Nothing plays slowly in a reel with the look: a slow replay has the
music and one hit in the place of its own sound.

On a film of 94 minutes the search took 11 minutes on about three cores of a Mac: 5 for the key pictures of the whole film (in parts, so that the lock for 4K is free in between), 5 for the best moments, and 1 for the cuts.

Two options of the request:

- `"look": false` turns all of it off: the plain reel of before (`versus.py` with its own sound, `loudnorm`, `music.py`).
- `"best_rally_last"`: `"auto"` (the default), `"always"` or `"never"`. `auto` measures the light of the best rally and of the clip that would be before it: the
  part over the far wall, and the court. When one of the two changes by more than 1.5 times, the clips stay in the order of the film and the last one is the
  final round. The result of the job has the numbers and the decision. On the first film the change is at most 1.13 times; on the second one, from
  the evening back to the afternoon, it is 3.1 times.

The track is fixed when the plan is made. A player who changes it while the reel is drawn keeps the first track (or no music) in this reel; the result says so in
`"music_refused"`, and the next run uses the new track.

**The opening with the players** has the design of the hand-made reel of 19 December 2026. How it is made:

1. `portrait.py` finds each player in the clips and writes the faces that it proved (`match/portraits-faces.json`). Only a box that the detector is sure of (0.85, `real_face` of `portrait_checks.py`, the limit of `faces.py`)
   proves who somebody is or becomes a portrait. Under it the box can be the back of a head, and to the face model the backs of all heads look alike: on one film (29 December 2026) two such pictures were the
   "proven faces" of a player who has the back to the camera in the clips, they pushed the player's real faces out, and the search then found the backs of other heads.
2. `portrait_search.py` reads the key pictures of the whole film (one a second, where the point finder saw a large body on the court of the match, by `bodies_on_court` of `point_finder.py`; without an exact
   court nobody is looked for) and keeps a face only when it is like the proven faces of one player (0.52 or more, `NEAR`: two different people came to 0.495) and more so than like those of any other. Around the 60 best moments of each player (`MOMENTS`) it reads one second in full size, asks again who it is, and
   scores the pictures with the factors of `portrait.py`; lowered eyes lose, a body that is turned to the side loses (`front`: shoulders narrower than 1.55 faces), and a picture with closed eyes is never a portrait, also not one of the clips (`eyes_open.py`, the known eye detector of OpenCV on plain numbers, because the OpenCV of
   the job does not have it; its data and licence are in `eyes_open.json`). The four best are cut out with the outline of `portrait()` of `versus.py` and the pixels of the film (without the contrast of the reel, which makes a dark shirt
   black), and the cut is judged too, also for a ball on the player (before the cut, grass in the sun looks like one). A player with no proven
   face, and a film that the job does not have whole, keep the picture of the clips. No face is better than a wrong face: with proven faces of fewer than four players, a face of the film
   can be the player who has none, so it must then be nearer still (0.55, `NEAR_FEW`) and clearly nearer than to the next one (0.15, `LEAD_FEW`).
   The noise of the film is not the same with each ffmpeg, so it must not choose the picture (`steady`). No number stands on one picture: every picture that is read of the second is judged (20 in a film of 60 pictures a second), and each factor is the middle one of three pictures. The turn of the head, the glass and the mesh before the face jump more, so they
   take the middle one of five (`JUMPY`). The eyes are the mean of five (`WAYS`), and the score is the mean of three. Two pictures side by side are near equal, so only one picture each 0.2 s can win (`PICK`).
   The sharpness is measured at one size for every face and with a soft rim (`fine`), so a face box that moves by a part of a pixel does not change it much. A smile, a closed mouth and a calm body count for much (`SMILE`, `MOUTH`, `STILL`), so two moments are seldom near equal.
   A short fault gives the place to the picture after it, or to the one before it: no sure face, a ball in front of the face (`BALL`), or eyes that are half open beside eyes that are much wider open (`LIDS`). Two near-equal pictures less than one second apart can still change places.
   The clips can have few and poor faces of a player: on one film 2 and 4 proven faces found 8 of 41 and 6 of 68 good pictures. So the search asks twice (`again`, 26 December 2026). The faces that it found, one for each moment
   of 4 seconds, go to the proven ones, and all measured faces are asked once more with the same limits. It does not read the film again, and it does not ask a third time (that took a wrong face). When two players of the larger
   set look like one person (`two_of_one`), the first answer stays. The search runs only when the opening can show the players: four sure names in the first match (`four_names` in the job), or the proof below.
   The proven faces of a player whose name is sure get the learned ones of the same player (`GALLERY`, `with_learned`, 29 December 2026), so a player who has the back to the camera in all clips is found too. The limits stay the same.
   The entry of the gallery can be the wrong person, so it has rules (`gallery_key`: the id first, then the same name, then a name that is one letter away; capitals and the spaces around a name do not matter). When two players come to one entry, neither gets it. With proven faces, the learned ones count as one face, their mean, and only
   from 0.52 (`NEAR`) to the proven ones. Without proven faces, only the entry with the same id or the same name counts.
   An entry with fewer than six learned faces (`LEARNED_LEAST`) is not used at all: not to find a face, and not to take one away. Learned faces that are too near to another player of the match are not used, and also not those of a player
   without proven faces when another player has fewer than two faces to compare with. How near two different people come is not the same on each film, so the film itself is the measure (30 December 2026): the entry must be 0.10 (`LEARNED_MARGIN`) further from the other player than from
   the player's own proven faces, or, when there are none, than the other player's own entry is from the other player's proven faces. From 0.45 (`ONE_PERSON`) it is always too near. An entry that two players share, or that itself looks like the clip faces of a third player, measures nothing. When nothing can be measured, the strict limit of 0.375 counts (`LEARNED_OTHER`).
   The clip faces of the other player can be too poor to show it, so the entries are compared too: from 0.60 (`ONE_ENTRY`) two entries are one person. Then the player without proven faces gets none of the learned ones; when both have proven faces, both keep those alone.
   When the entry of the same id does not look like the proven faces (under 0.363, `SAME_FACE`), one of the two is wrong and nobody can say which: the player gets no portrait,
   and the log and `portraits.json` (`"no"`) say why. One proven face alone can be a poor picture of the right player. When it is from 0.20 (`LONE_LIKE`) like the entry, and still 0.03 (`LONE_LEAD`) nearer to it than to the proven faces and to the entry of every other player, it is left out, with its picture, and the entry stands alone under the checks above. When it is not, or when the entry fails there, the player gets no portrait. Only an entry with the player's id does that: one that was found by the name can be of another person with the same name, so it is not used, and the player keeps the portrait. When two players look like one person only because of the learned faces, those faces go and the film is asked again. A player who stands on learned faces alone is one person with another from 0.45 there (`ONE_PERSON`), and not from the 0.60 of two sure names. Without four sure names no gallery is read.
   When two or more players stand on learned faces alone, their entries can be exchanged and no face of the film speaks against it, so `ways-out.json` says it. The log has one line for each match with the likenesses that decide (`numbers_line`): how near each entry is to the own proven faces, to those of the others and to the other entries, the limit, and the room that is left.
   At the end each chosen face is asked once more, whatever chose it (`not_own`): it must be 0.10 (`OWN_LEAD`) nearer to its own player (the mean of the proven faces of the clips and the learned faces in use) than to the proven faces, the learned faces and the chosen face of each other player. If not, the player gets no portrait, and `portraits.json` and `ways-out.json` say why.
   Nobody else is in a cut-out (`second_person`, 29 December 2026). A person behind the player whom the outline touches is one piece with the player, so the count of loose pieces does not see that person. The person detector and the pose model look at
   the picture of each cut: two points or more of another body, in the cut and further than 0.6 of a face from the player's own body, refuse it. A head right beside the player's head is too near to the player's own body for that, so the points of a head also count
   when they are further than 0.6 of a face from the middle of the player's face. Such a point does not count when it lies on the player's own trunk, arms or legs, or within 0.25 of a face from them (`ON_BODY`): there the pose guesses the head of somebody who is hidden behind the player, and the cut-out is clean. A cut in which no pose has the player's face is refused too. When all cuts of
   a player are refused, the next six moments are read and cut (`next_ones`). When these fail too, the picture of the clips is cut with the same checks (`from_clips`). When that fails too, the racket stays. Not seen: a second person whom the person detector does not find.
   The 60 moments of a player lie 4 seconds apart. When a player has fewer, the other seconds of the same moments are read too, up to the same 60 (`to_read`, 29 December 2026): who looks down in the best second can look up in the next one.
   No portrait ends in a straight line (`mended`, 26 December 2026). The second in full size is read in a window that stands still, so a player who walks can leave it. When the outline of the portrait that won runs along a side of its picture, the
   same picture of the film is read once more with the window around the face. The moment does not change, and a portrait that is whole is not touched. When the film itself ends in the body, the player gets the best other moment with
   a whole body, as if the first one had not been there: a moment that is not cut yet is cut when it can be better than the whole cuts, and then a cut that ends straight too is read again when it is still better than these. The cuts that were refused, for example for a second person, are read again only when nothing is whole. When there is none, the cut stays, the list of the ways out says it, and the check below fails.
3. `fight_card.py` draws the card. It gives every face the same light, a white edge and a hard shadow. In the wide picture of all four no face stands under VS (`beside_vs`).
   In the tall picture the lower head moves down when the hair would go over the tape of the upper player or under VS (`below`); the chin stays over the lowest tape and, on the card without names too, over the row 1570 (`SAFE`). A short cut-out is drawn smaller, so that its body still ends behind the tape and its head stays under the line above (`shorter`).
   With all four, the two heads of a row are on one line, the lower of their two places (`level`). When a chin then goes too low, both are drawn smaller by one factor (`smaller`, not under 0.8); when that does not help, for example with an arm far over a head, the chins go first (`lower`).
   A face beside a racket keeps its own place.
   VS stands on the edge of the tape between the two rows, and the heads make room for it. When it still covers a part of a player of the lower row, for example the hair of one who leans, or a face of the upper row, it goes higher or gets smaller (`vs_place`, on the real pixels, after every head has its last place and size). It never lies on a face of the upper row.
   Each small name plate stands under the middle of what the card shows of its player, not under the face (`under_pictures`), and two plates of a row keep a space. In the tall picture of a pair the big plates do the same, and the upper one keeps off the hair of the lower player (`off_the_hair`). A long name gets smaller and stays in its half.
   In the wide picture of all four no small plate lies on the slanted net between the pairs (`off_the_net`): the edge of the net beside the plate is the limit, with 8 of 1080 between them. A plate that has too little room moves to its partner, and the partner makes room. Only when two names do not fit beside the net, the longer one gets smaller (`beside_net`).
   The lower name plate comes in with its player, and the four small plates come up at one time, so no frame shows a plate without its player or plates at different heights.
4. `opening_shots.py` runs after `follow` (`opening_hits` in the job), because it needs the tracks. A hit counts when the body, the sound and the point agree. A sound that comes while the hitting hand still goes up is not the hit: on one film such a sound put the flash three pictures before the contact. `<opening>.json` has `"shots"`, or
   `"no_shots"` with the reason.

**Portraits without names** (the owner, 26 December 2026). The names are shown all or nothing. When not all four are sure, the opening shows the four portraits in their pairs without a name, or the plain card (`pairs_without_names`
in the job, `portrait_checks.sure_without_names`). No name and no gallery is read for it:

- **Four sure portraits.** `portrait.py` runs with `PORTRAIT_NAMES=0`: a proven face is clearly nearer to its player than to the other three (`own_face`), and no two
  players may look like one person (`two_of_one`, with the strict limit 0.45 for all: a name helps nobody). `match/portraits-sure.json` has the times of these faces. The search in the film stands on the same faces, and at the end each of the four has a cut-out.
  Each player is proven by (a) proven moments in two different clips or more, or by (b) proven moments in one clip and the film. Two moments of one clip are one witness. For (b) the **first** pass of the search, which has the faces of the
  clips alone, must give the player 8 moments (`FILM_MOMENTS`) in 3 separate stretches of the film (`FILM_STRETCHES`), all between the first serve and the end of the last rally of `match/point-finder.json`. A stretch ends when 60 s or more pass (`STRETCH`). A face outside that time does not count, nor one that is near to a second player too (0.52), nor
  two different faces of one picture. The four must be four people (`two_of_one`, 0.45) in all faces that the search uses, also when (a) proves all four. The second pass leans on the first, so it is no proof. `portrait_search.first_proof` counts, `portrait_checks.film_no` judges, and
  `match/portraits-film.json` keeps the times. A player with no proven moment in the clips means the plain card, and no search. When the film does not prove a player, the search stops when the film is read, before its long part. An
  error or no time left means the plain card. With four sure names nothing changes because of this path. The second pass, the repair of a cut-out and the limit of time are for both.
- **The picture is of the match.** Without names the search takes its pictures only from faces between the first serve and the end of the last rally: the proof and the picture stand on the same ground. Without a list of rallies it takes no picture of the film, and the clips give the portraits.
- **Two sure pairs.** Partners stand at one end of the court. All clips with two players at the near end must say the same two pairs, and each pair needs one clip in which both have a proven face. A clip with more
  people on the court than the play has (`"crowd"` in `clips.json`: five in one still, or three at one end in two stills in a row) proves no pair. That is the only sign of a fifth person: `who.py` puts everybody into one of the four tracks, so somebody who takes the
  place of a player is not seen. A request with more than one match gets the plain card: which clip is of which match leans on the names.
- Three portraits are none: no racket stands in for a player here. A portrait that cannot be read stops the tool, and the plain card is made.

The card has the same scenes and beats. It has no plate and no tape that waits for one: the tape is thin, the faces are larger, and in the tall picture the mark stands on the lowest tape. The announcer says "One court, two teams!". Without sure names the
share files and the poster show the portraits of players whose names are not sure.

`reel.json` says what is in the opening, in each reel with the look and in each fast reel: `"names": {"shown", "why"}` (a tag in the reel can still have a sure name) and `"portraits": {"shown", "why"}`. When only one of the two layouts has them, `"wide"` and `"tall"` say
which one. `"earlier_run": true` means that this run drew no opening: the one of an earlier run is in the reel. The `why` of the portraits, and the way out `players`, say which rule proved each player, or which guard failed.

`look_checks.py` judges the opening on the finished reel: `opening_hit_off_the_beat`, `opening_hit_not_seen` (no flash), `opening_hit_without_its_sound`, `still_picture_in_the_opening`,
`sound_not_as_long_as_the_picture` (the reel, and each opening in its own file) `names_the_match_does_not_have` for each name plate, and `portrait_ends_in_a_straight_line` (it looks at the files of the cut-outs).
`still_picture` judges the clips. In the tall reel it measures only the lines that hold the picture of the film (`film_rows`; the width of the window is in `follow/`), not the bands: with a wide window the bands are half of the screen and
hardly move, so a film in which the players wait looked still, and a clock on a band can hide a film that stands. The wide reel and a tall reel without bands are measured whole, and so is each clip without a list that can be trusted
(`window_list`: no file, a broken one, no width that can be drawn, or the windows of another clip; `render.py` plans up to three windows more than the clip has pictures). The log then says which clip, and why.
Longer than 0.4 s without movement fails, counted with the picture rate of the file. Between the bands of a tall clip a picture stands when it differs by less than 0.03 (of 255) from the one before it (`STILL_FILM`): the video codec takes the noise out of a quiet scene. 20 made scenes of
players who wait (30 and 60 pictures a second, light and dark, with and without a title) pass; with the limit of before, 0.15, 14 of them failed. 70 stretches of 1 s of one picture, also under a title that moves, fail. The space between the two is small: a stretch
that stands (longer than 0.4 s) needs a limit over 0.0194, a scene that waits one under 0.0347. A picture that stands only a little longer than 0.4 s can pass, because the noise of the codec cuts it in two.
What is measured on the whole screen keeps 0.15 (`STILL_CARD`): the openings, the clips of the wide reel, and a tall clip without bands or without a list. A title slides over the film itself there, and that alone is 0.02 to 0.11: with the low limit a film that stands under it would pass. So there a
quiet scene can still fail.
A known limit: the film lines are about half of a tall screen, so a moving graphic that lies on them hides a film that stands about twice as easily as on the whole screen.

**The time of the portraits.** All portraits of an opening, with the cut-outs and the repair, must be ready 28 minutes after the step `openings` starts (`PORTRAITS_BY` in the job; `REEL_SEARCH_LIMIT`, two hours, on a Mac, which waits for the film). `portrait_search.py` looks at the clock
before each picture, each moment, each cut and each picture that is read again, and one step that hangs is stopped 30 s later (`backstop`). A read of the film ends with that time (`read_film`): the command and the lock around it have a process group of their own, and the whole group is stopped. The drawing has 30 minutes at most, so the step ends before the hour of its machine. The portraits step needs 7 GB (the model that cuts a person out; more on a Mac without `MallocLargeCache=0`).

**The place and the date.** The app sends the name of the venue and the start of the match on the venue's clock (`"venue"`, `"date"`: `fastReelStart.ts`). Both cards show the day of the
match (`day_of` in `fight_open.py`), with the clock of the film when that is the same day; without a day of the match it is the day of the film, and without both they say "PADEL TIME" and no date. A match without a venue has the date alone.

**More than one match in a film.** The opening is for the first match only (the one that the film was sent for): its names, its faces, and hits of its clips alone (`"match": 1` in `match/clips.json`).
Clips of a second match are in the reel, without an opening of their own.

**Names.** An emoji is left out of a name, on both cards. A pair with a letter that no font has becomes "THE OTHER PAIR". The opening with the players (`fight_card.py`) is made with names only
when every player has a real name (`stand_in` in `fight_open.py`: "Player 1" is none) and one or more have a portrait. When it fails, or no font has the letters of a name, the job makes the
card with the names, then the card without names; when that fails too, the reel has no opening. The result says which (`"openings"`). The voice reads Latin letters only: another name is shown
and not said. The job image has the Noto and Thai fonts. A run on the Mac needs `HL_HOME/fonts` (Barlow Condensed) and three fonts that macOS has:
Tahoma Bold (Thai, Cyrillic, Arabic), Hiragino Sans GB (Chinese, Japanese) and Arial Unicode (the rest).

Numbers that come from two films only: `SURE = 0.65` (a rally of 0.68 had the end of the hand-made reel, one of 0.64 ended 5 s late) and the light limit 1.5. Look
at both again with more films.

**Without the look** (`"look": false`) a reel is what it was before the look, and only the times of its pictures differ. The join starts the picture 0.021 s after the sound,
and the last copy made that one whole picture (0.033 s). `GRID` now counts from the first picture, so the reel starts at 0, as `look_mix.py` does for a reel with the
look (`FROM_ZERO`). The coded pictures, their count and the sound are the same. The parts of such a reel are not whole pictures long, so some pictures move by one and
others keep their time: on two real reels each picture was 6 to 34 ms after its sound, and is now at most 17 ms from it.

Known limits, and work for later:

- `look_checks.py` and `reel_qa.py` each decode the finished reel. One pass could serve both.
- `look_mix.master()` encodes the sound two or three times until the level is right.
- `finish_layout` copies the joined file once where a rename is enough.
- The window of the tall reel can lose a player who hits near the side of the picture (`qa_play`; seen on the first clips of one film). It comes from
  `tallfollow.py`, not from the look.

Checks: `test_look_plan.py` (the rules, on numbers) and `test_opening.py` (the opening with the players, its portraits and its hits), both in CI and the gate, and `test_look_reel.py` (a made-up match through the real functions of the job; in the gate with
`GATE_LOOK=1`), all with planted faults. `TEST_THREADS=2` holds every ffmpeg of these tests, of `test_finalpart.py` and of `test_finish_reel.py` to 2 threads.

### A whole film, with no person (`modal/fastreel.py`, "whole", 27 November 2026)

The owner's stage A: a player who sends the whole film ("Full reel") gets the fast reel's job with no person, as the
note desk made it by hand the night before (below). How it flows:

1. The reel host joins the parts (`assemble` in `modal/serve.py`) and tells Kicksmash (`POST /api/reel/upload`).
2. Kicksmash answers with the job's start request marked `"whole": true` (`fastReelStart`), when the match has two
   pairs of two, as for clips. With no start request (another line-up), the note desk wakes as before.
3. `assemble` starts `make` with it. The step "clips" for a whole film (`whole_film`):
   - `film_sound` reads the sound track alone (`ffmpeg -map 0:a:0 -vn`: the demuxer skips the picture, so the 4K
     film is never decoded) and runs `film_plan.js longest`: the Rally Finder's core, then the full reel's own plan
     (the owner, 27 November 2026: "the clips should focus on the longest rallies"). No warm-up (`afterWarmup`, the
     rule of `plan.py`); rallies of 8 s or more from the first hit to the last, the longest first, each from 4 s
     before its first heard hit (a far serve is quiet) to 4 s after its last; 12 stretches and 320 s at most, more
     than the reel needs. `fast_points.py` then leaves out what is not a point and keeps the 6 longest points
     (`WHOLE_KEEP`). On the film of 24 November: the warm-up ends at 7:30, 8 stretches of 319 s. The plan stays in
     `match/film-plan.json`; a plan without `"plan": "longest"` (the phone's, before this) is made again. The
     phone's own plan (`planOf`) is unchanged and still held line for line to the phone's.
   - `film_stretch` decodes each stretch from the camera file on its own machine, and `film_join` writes what the
     step writes for clips (`film_clips.py`, the work that `fullclips.py` does by hand).
     - **Who cuts.** On a Mac the video chip reads the film and writes the files. The size (`scale`, lanczos) and the colours (`TONE`) between
       them are software's own filters, the same words. `has_chip` asks ffmpeg, not the name of the machine. With no chip (Modal), or with
       `CLEAN_CHIP=0`, software does all of it. Software also cuts a film that is **turned** (a display matrix of 90, 180 or 270 degrees).
       The log says for each stretch who made it, and the job's result has the numbers (`clock.film.by`).
     - **Upright.** `probe` gives the size as a player shows it, and clean4k.mp4, proxy.mp4 and the key frames have upright pixels and no
       rotation tag.
     - **A damaged place in the film.** ffmpeg leaves out pictures that it cannot read, ends with code 0, and later pictures fill the
       number: the picture then runs ahead of the sound. So the chip stops at the first error (`-xerror`), and each cut writes down the
       film's time of each picture (`seen_times`); `out_of_step` wants the first one at the start and one steady step after another. When
       that fails, software cuts again and puts each picture at its own time (`fill`): the picture before a hole stays until the film goes on.
       The clock of a phone is not exact either: after about 135 s the picture is more than 0.06 s from the sound (`DRIFT_MAX`; measured: 0.0134 s
       in 30 s). Such a stretch is cut again in the same way (the chip, where it can), with each picture at its own time.
       Lost sound becomes silence (`cut_sound`). A hole of more than 2 s (`HOLE_MAX`) stops the job with the film time in the error. The
       result has the holes under `clock.film.damaged`.
     - **What the chip costs and gives.** Measured on six stretches of 10 s of two films (4K, 60 a second, HLG, to 2880x1620, 3 threads, a busy Mac),
       against the same picture with no loss: 15 to 16 s for a stretch, and software 31 to 40 s. The chip's file is nearer to the film than software's
       (Y 44.7 to 46.6 dB against 43.6 to 46.2; VMAF 97.6 to 99.3 against 97.1 to 98.8), and it is about twice as large. On the mean, Y, Cb and Cr
       are 0.05 of a step of 255 from the film at most. Until 25 December 2026 the chip also made the picture smaller and a 3D table made the colours: that
       was 23 to 25 s, 0.15 of a pixel to the right and down, and 2% less fine detail.
     - **`"clean_half": true` in the start request** (off by default; only `true` itself counts): `clean4k.mp4` keeps every second picture of a
       film with more than 40 a second. The times, the sound and the 1080p copy stay the same. It saves almost half of the cut on the
       chip (20 s of film on a busy Mac: 16 s and not 29 s). The reel of a film of 60 then has **no replays and no slow
       reactions**: `no_slow_parts` takes them out of the plan, and the job's result says how many and why (`clock.no_replays`). A film of 120
       or more keeps them: the half of it is still 60 real pictures a second. `render.py`
       takes a replay from the clean file only at 99% of the pictures that it needs (59.34 a second at half speed); with less it
       would show pictures twice. `serve_reader.py` still gets the right times, but at more than 30 a second it sees each picture twice. `ball_4k.py`,
       `ball_wasb.py` and `ball_tracknet.py` want all the pictures: do not use the option for them.
   The steps after it are the fast reel's, with the same progress on the match page (a first report at 6% once the
   sound is read).
4. `honest.py` decides what the reel may claim. A score box, the winner of each point and the numbers go in only
   when every match has a set score, the sound heard at least the points the set scores need (four a game, a
   tie-break's seven; every rally of the whole film counts, so it is the most the film can hold), and a sure winner
   was read for each of them. No step reads a winner yet, so today such a reel has none of the three, and
   `honest.strip` takes them out of `points.json` if a later step ever writes them. `reel.json` keeps
   `"score": {"shown": false, "why": "no_score" | "few_points" | "no_winners", "found", "need"}`, the post of the
   reel carries `"noScore"`, and the match page shows the reason as a row of the fold under the reel (below).
   `share.mp4` is made as for every fast reel (`finish_layout`).

### The colours of a clip (`reel_colour.py`, 25 December 2026)

The cut gives every film one fixed curve, `TONE` (the house tone). The best reel made by hand has its own colours for each clip, and no orange
haze. `reel_colour.py` is that work in the job, with no person and no number of one venue, phone or hour.

- **Where.** `film_clips.join` (a whole film) and the step "clips" of `fastreel.py` (a phone's cut) call `measure` one time, where `clean4k.mp4`
  is made. It reads the key pictures of `proxy.mp4` at 480 columns, 12 for each clip at most, and writes `look.json` (what each clip got, and why)
  and `look/veil-NN.png`. **The files of the cut do not change**: the court, the ball, the players and the end of a point are found in the same
  pictures as before. `render.py` puts the colours behind its read of the film (`coloured`): the wide reel, the tall reel and the replays, whoever
  cut the film. A work folder without `look.json` is drawn as before, byte for byte.
- **The grade.** `plain` and `undo` take back the last step of `TONE` (ffmpeg's `eq`), with the exact sum of ffmpeg: `eq` drops the rest behind the point
  and makes every colour about one code too green. Then come the black, middle and white of the clip (0.5, 50 and 99% of the light, half the
  film's and half the clip's), a soft S and 30% more colour. Skin gets almost no more colour, and orange skin comes back (`SKIN_MOST`). Strong grass gets
  less. Cloth and walls keep their colour: a red or orange that is stronger than skin gets is let go. A colour that is too strong for its light gets weaker (`in_range`), so no side of it is cut off; a bright yellow gives light and not colour,
  so the ball under a lamp stays yellow.
- **The veil of a low sun.** The camera stands still, so the median picture of a clip is the empty court. Its dark things are compared with the same
  dark things in the clearest third of the clips. A veil adds an even, warm light to them. It is taken away only when all of this is true: 3 clips or
  more have the same view in a like light (`SAME`), the veil is strong (`LEAST`), it is warm and not white, and it explains the difference
  (`LEFT`). If not, the clip keeps its haze, and `look.json` says why. Both signs decide together, and **both limits come from one film with haze**. A veil
  is taken away when the first number (red light at the strongest place) is 0.45 or more and the second (what the veil does not explain) is 0.45 or less. All
  69 clips that were measured (bold: taken away; –: under 3 clips with this view). The nearest misses are 0.43/0.90 and 0.22/0.45: each is held by the other sign.

  | film | red at the most / left over, clip by clip |
  |---|---|
  | IMG_7826 (blue court, low sun) | **0.52/0.29**, **0.52/0.28**, **0.54/0.23**, 0.22/0.45, 0.19/0.59, 0.10/0.80, 0.09/0.87, 0.11/0.84, – |
  | IMG_7705 (blue court, day to night) | 0.22/0.74, 0.23/0.77, 0.28/0.77, 0.26/0.74, 0.25/0.88, 0.29/0.86, 0.43/0.90, 0.21/0.82, 0.23/0.50, 0.16/0.55, 0.03/0.86, 0.03/0.84 |
  | IMG_7788 (under a roof) | 0.15/0.84, 0.12/0.63, 0.12/0.91, 0.06/0.76, 0.09/0.73, 0.03/0.80, 0.04/0.81, 0.04/0.89, 0.06/0.78, 0.03/0.87, 0.04/0.84, 0.05/0.80 |
  | IMG_7679 (blue court, clouds) | 0.02/0.87, 0.13/0.52, 0.03/0.97, 0.04/0.68, 0.00/0.99, 0.01/0.93, 0.00/0.99, 0.03/0.71, 0.00/1.00, 0.02/0.91, 0.17/0.86, 0.15/0.66 |
  | a hall with a green court | 0.00/0.96, 0.03/1.40, 0.00/0.95, 0.00/0.98, 0.03/0.98, 0.00/0.99, 0.03/0.99, 0.02/0.73, 0.00/0.97, 0.01/0.89, 0.01/0.99, 0.00/1.00 |
  | a grey court under a roof | 0.08/0.68, 0.10/0.59, 0.06/0.72, 0.03/0.86, 0.02/0.96, 0.02/0.92, 0.01/0.97, 0.03/0.89, 0.02/0.85, 0.04/0.92, 0.04/0.91, 0.06/0.97 |

- **Never worse than before** (`pull`). The job measures 4 small pictures of each clip three ways: as shown without this file (the house tone and the far
  light), with the full grade, and with the grade held back. In 9 x 16 tiles no tile may have over half a point more burnt pixels (245 and up). If one has, the bright end
  comes down (`HELD`), in steps, until the clouds and what stands behind the glass have 90% of the form that this grade can give them. Then the ball: four colours of a
  ball are laid on the middle colour of each tile, sharp and mixed with it (a fast or a small ball is a pale spot). The yellow of the ball gets stronger, by one step for the
  whole film. A ball is harder to see where it has under 90% of the contrast of before and is not easy to see in any case. With more than 8% of such places the clip keeps the
  house tone; one odd place decides nothing. The clips whose haze is taken away decide together, so a reel does not jump from orange to blue. The log line of the clip and `held`
  in `look.json` give the numbers. A clip that lost its own grade says why, its haze "stays", and the grade that it did not get is in `tried`.
- **Not sure.** Fewer than 4 pictures, almost no difference between dark and bright, a black or a white clip: the clip keeps the house tone. So does a film
  that is not HDR (its phone has made its colours), and so does every clip when the measurement fails. It never stops a reel.
- **A broken file.** `find` checks every number of `look.json` and the picture of the veil, and `sure` draws one small picture with the colours and without them. A
  number that is no number, a file that is cut off or missing, a filter that ffmpeg does not have, a black or an even picture: the clip is drawn in the house tone, and
  one line of the log names the cause.
- **The far light.** Behind a dark court stands a bright sky, and `exposure.py` makes that upper half darker. On a clip with its own grade `exposure.py` is off, because a
  sky that is made darker after the colours is grey. The clip gets its own far light (`far_light`) in its place: the same soft mask, on the picture before the colours, with a bend (`BEND`) that keeps the depth of the clouds. It is as strong
  as needed, down to half the light (`FAR`), so that the far half is no brighter than without this file ("far" and "far half" in `look.json`). It also takes contrast from a ball in
  front of the sky; more colour for pale yellow gives it back (`PALE`), as `exposure.py` does. With no far light the far half of film IMG_7826 was 45 of 255 brighter, and the
  check `qa_exposure` of the reel failed.
- **The dark end.** The dark half of the light is nowhere darker than the house tone shows it (`least` of `curve`), so dark clothes near the camera keep their folds.
- **The cost.** The tall reel colours only the columns that it shows. For 3 s of film at SCALE=1.5 the colours take 3.5 to 4.8 CPU seconds in the
  tall reel (6.7 to 9.0 with all columns) and 5.4 to 8.1 in the wide one; the far light adds 3 to 4 in the wide one and 1 to 3 in the tall one (measured on a busy Mac); the measurement takes about 2 s per clip. The steps are not one table: that moves some pixels by 5 to 20 of 255.
- **Known limits.** The job measures the burnt pixels before `render.py` sharpens the picture: thin net lines before a bright sky can get a few more. The guard
  lays a ball on one picture of each place, so it does not see every place that a ball flies past. The clean clips of the video chip are about twice the size of the software ones, so a later read takes 29 to 39% more time. No film in PQ was at hand. Haze
  was seen on one film only. The ffmpeg of the job image was not run with these filters: if it does not have them, the house tone stays and the log says so.

Checks: `python scripts/highlights/test_reel_colour.py` (numpy, opencv, an ffmpeg with zscale; `HL_HOME` with `fonts/` for the drawing).

### A fast reel without names (`"reel": "fast"`, 25 December 2026)

`"reel": "fast"` in the start request leaves out the step "people and names" (315 seconds on the film of 25 December). The reel is then the one that the job
makes today when no name is sure: no names on the players, no faces, no score box. The opening keeps the team titles of the request: they point at nobody in the picture.

- `reel.json` and the answer of the job say it: `"names": {"shown": false, "why": "fast_reel"}`, and the same for `"portraits"`. `clock` has `"names_left_out": "fast_reel"`.
- The openings start beside the court step, because they need nothing from the film.
- The texts of the app do not know this reason yet. The app shows its text for "not sure who was who".
- Without `"reel": "fast"` nothing changes.

### The reel on this computer (`local_reel.py`, 25 December 2026)

One command makes the reel from the film alone, with no Modal machine:

```bash
python local_reel.py FILM.MOV --out WORK --assets ASSETS --plan points --request MATCH.json --wrap "/path/to/lock.sh"
```

**Without options the reel has everything that the job makes today:** names where they are sure, faces, titles, the score box when the score is sure, the same picture rate, and parts
drawn from a clean file of 3840. What runs beside what never changes the reel. An option that gives up something for time is off until you ask for it:

| Option | What the reel loses | What it saves |
| --- | --- | --- |
| `--fast` | No names on the players, no faces, no score box. The rallies, the titles and the wide picture are the same. The window of the tall picture can move a little differently, because the tracker does not know who is who | The step "people and names": about 5 minutes with 8 cores (315 s, measured on 25 December). The tracks of a clip also start before the last clip is cut. The answer and the post to the app say why the names are not there (`names.why`: `fast_reel`) |
| `--width 2880` | The parts are drawn from a clean file of 2880, not 3840, so the picture of 1080p is a very little less sharp (SSIM 0.998 against 3840, wide and tall; one second of one film, without graphics) | The clean file has 44% fewer pixels: less to cut and to draw, and two drawings can run beside each other with `--wrap`. The minutes are not measured |
| `"clean_half": true` in the request | A film under 120: no replays and no slow reactions ("Who cuts", above) | Half of the cut on the video chip: about 1.2 s for each second of play |

On a Mac the video chip cuts the clips ("Who cuts", above). Its picture is not byte for byte the one of the job on Modal: the colours differ by less than one step of 255, and fine
detail is about 2% softer. The tracker sees these pictures too, so the window of the tall picture can also move a little differently. `CLEAN_CHIP=0` before the command cuts in software, as Modal does. It is slower.

The job on Modal also has things that this computer may not have. The run starts with a list of them (`not_here`, also in `times.jsonl`): the sounds of the crowd (`cheers/`; not in the list while the cheers are off, see "Ways out"), the known faces of players
(`gallery/faces.json`), the man/woman model (the Python package `transformers` and the weights in `ASSETS/clip-vit-base-patch32/`; without it and without the faces fewer names are sure), the question to the
players who is who (`ask_names` in the request), and the paid reader of the serve when the request asks for it (`"read_serves": true`; below). The runner never pays, and it never downloads in a run.

**The paid reader of the serve is off, here and on Modal** (26 December 2026). `read_serve` (`serve_reader.py`) asks a model where the serve of a clip is, and moves the start of the clip there. Only
`"read_serves": true` in the start request calls it. Without that no key is needed in a run, nothing is paid, and a clip opens where the plan says, on both machines. The answers of an earlier paid run
(`match/serves-cache.json`) are not used either. A deploy still wants the secret `anthropic-secret` to exist, because the function that holds it is part of the app.

**Ways out** (26 December 2026). When a step fails, the job often goes on with something poorer, here and on Modal. The reel then comes, and it is another reel. Each way out that was taken is in
`"fallbacks"` in `reel.json` and in the answer of the job (`result.json` here): `{"step", "used", "why"}`. The last lines of the log print the same list, or `ways out: none`.

| Step | When it fails, the job uses | `"strict": true` stops the job |
| --- | --- | --- |
| `court` | a court found in the pictures, or the court of the place | yes, before that court is written |
| `point finder` (`"plan": "points"`) | the rallies by the sound alone | yes, before a clip is cut |
| `ball in the pauses` | the points of the finder with the joins that are proved: a rally with a high lob can be in two | no |
| `portraits` | the portraits of the clips without the search in the film, or a racket in the place of a player. Without four sure names it is only a search that broke off | yes |
| `opening` | the card, the card without names, no opening, or no hits before the title | yes |
| `4K source` | the 1080p working copy, enlarged: a soft part | yes, before the finish |
| `players` | fewer than four names are sure (`why` has the number): `portraits without names`, or `the plain card, without the players` (`why` then also says why not the portraits; also when the search for them ran out of its time) | only with `"need_names": true` |
| `portrait candidates` | the other cut-outs of the players, because one picture could not be cut out; in an opening without names also a player who has no portrait, so the plain card comes; and two or more players who stand on learned faces alone, because nothing can show that their entries are exchanged | no |
| `opening of an earlier run` | an opening of which nobody wrote how it was drawn | no |
| `man/woman model` | the names from the other signs | no |
| `rallies`, `film` | a reel without a rally that the finder gave wrongly; still pictures or silence where the film is broken | no |
| `colours` | the house tone, for all clips, for one clip or for one part | no |
| `tall window`, `ball` | the older window that goes after the ball alone; a window, a replay or a fire without the ball | no |
| `net line`, `tracks` | the net of an average court; the net line without the feet of a clip | no |
| `best rally last` | the order of the film, or a light that was measured above an average court | no |
| `replays` | no replays and no slow reactions: the clean film has under 60 real pictures a second (`"clean_half": true` left fewer, or the film has another rate). A film of about 30 a second keeps its replays, with each picture twice | no |
| `replay` | a replay of the plan is not drawn, because its new times do not show the shot whole any more. A point whose last shot nobody can prove is no way out: `no_replay` in `reel.json` says why, for each clip | no |
| `beat of the music`, `music` | plain cuts, or a track that is not on the beat; the default track, the track of the cuts, or no music | no |
| `announcer` | an opening or a round title without its voice | no |
| `choices` | the choices of the request, because the player's `choices.json` is not there or cannot be read | no |
| `cheers` | no cheers, also when somebody asked for them: their timing is not proven yet (`CHEERS_TIMING_PROVEN` in `fastreel.py`) | no |
| `clock` | no time of the day in the corner | no |
| `poster`, `public version` | the picture at 4.6 s of the opening; no `share.mp4` | no |
| `log` | what the step made: a line about a way out was there, and nobody could read it (`why` has its begin) | no |

`"strict": true` in the start request (off when it is not there) stops the job at the first step with a "yes", and the error names the step and the reason. A refusal counts too: a film that the exact
court refuses has another reel. A new player is a normal case in the app, so a name that is not sure is in the list and stops nothing; a run that compares two reels sets `"need_names": true` as well.
On this computer a whole step that breaks still ends the run, with or without the switch. `match/ways-out.json` keeps the list of the steps that a second run skips. A program of the engine says its way out with
`ways_out.say(step, used, why)`: one line in its log, which the job collects. The checks of the finished reel, the score, what is left out of a text and the hits before the title have their own places in `reel.json`. When the
app does not take the address of the reel, the last line of the log says `THE APP DOES NOT KNOW THIS REEL`.

**Threads and downloads on Modal** (26 December 2026). Each step of the job begins with `few_threads(<its cores>)`: onnxruntime, torch, OpenMP and OpenBLAS then take that many threads, through
`local_site/sitecustomize.py`, the file that does it here. OpenCV takes one, as here: a step already works on more pictures at once, and its threads would come on top. The four people detectors share the
threads of their step (`beside`). ffmpeg keeps its own number, except where a program measures its pictures (the court, the film report, the point finder, the faces): there it has 4 filter threads on every
machine, here too, whatever the cores of the step (`measured.py` says why). A run downloads nothing and installs nothing: the models are on the volume, and the image with the man/woman model
is offline (`HF_HUB_OFFLINE`) from its download line on.

It runs `run_make` of `modal/fastreel.py`: there is no second copy of the steps. Only what Modal gives is made here (`local_reel.py`: the store, the calls
to other machines). Each step is a process of its own.

- `--out` is the work folder of one film, one width and one version of the code (after a change of the code, take a new folder), with no space, quote or `{}$` in its path. The reel comes in `WORK/reel/`, the answer of the job in `WORK/result.json`.
- `--assets` has the same folders as `assets/` on the store: `models/`, `fonts/`, `endcard/feedback.png`, `kicksmash-music-<name>.mp3`, `cheers/`. Also `gallery/faces.json`, which the store has beside `assets/`. Another folder than last time takes the place of the old one, with nothing left of it.
- **A failure stops the run.** The error names the step and its log. The same command goes on where the run stopped. A step that was stopped halfway starts again from its beginning. No process of the run
  stays after a failure or a signal: each is asked to stop (SIGTERM) and killed 15 seconds later, the innermost first, and the lock is given back. The second ways of the job
  (no exact court: the plain court; no finder: the sound plan) hide a broken step, so they do not run here after a crash.
- **A step that hangs is stopped** (`LONGEST`): an hour of work, or two or three for the long steps (`openings`: three without sure names, else one), and four for the finder with the ball. That is about 20 times what they took on a film of 116 minutes. The time that a step waits for the lock does not count, but the time that it has the lock does.
- **The core budget** (`--cores`, by default three quarters of this computer): a step starts only when its cores are free. The table is in `cost`. The step "people and names" starts as many detectors as fit (`PEOPLE_PROCS`; four on Modal), with the same result. A step can use a little more or less than
  its number: `cores_used` in the log says what it used.
- **The memory limit** (`--memory`, by default half of this computer) works in the same way, with the measured need of each step. It is a plan, not a wall: the runner
  does not stop a step that takes more. A step that needs more than the limit runs alone.
  The largest is the opening with portraits: 7 GB for the model that cuts a player out, and the search beside it. On a Mac it took 14.7 GB, because macOS keeps large blocks that a program gave back; `MallocLargeCache=0` ends that, with the same pictures.
- **No step waits for ever**: a small step may go before a large one that does not fit yet, but after two minutes the step that waits longest is the next one.
- **One read of the film at a time**, always. `--wrap` puts a command before each read, for example a lock that other jobs use too. With `--wrap` and a clean file wider than 2880 (the default is 3840) a drawing is a 4K read
  as well: it runs behind the same command, so one drawing at a time. So does the picture for the poster from an opening in 4K, and a whole finish with `"master4k"`. Without `--wrap` the drawings run beside each other.
- `--disk` (10 GB by default) stays free: the run looks every 10 seconds and stops when there is less.

**What runs beside what.** With names, the clips are cut first and then go on together: the names need all of them. With `--fast` there are no names:
each clip gets its ball and its tracks while the next clip is cut. This is possible because the clock of the reel is known before the first cut. The drawing waits: with the look, what a clip shows
depends on the clips before it (the beat) and on the rally that goes last. The openings run beside the tracks; they need the track and a still of the clips. A plain reel (`"look": false` in the request)
goes further ahead: its openings run beside the court step, and each clip is also drawn while the next one is cut (not from an HDR film: the colours of a clip are measured on all clips together). A part that was drawn ahead is used only when its plan, its tracks, its ball and its corner (the clock, the score) are the same as those of the job. Else the job
draws it again. The run asks once when the film began, so that no drawing waits for the film.

**The time log**, `WORK/times.jsonl`: one line for each step, with `step`, `clip`, `start`, `end`, `seconds`, `lock_wait_s` (waiting for the film), `core_wait_s` (waiting for the
budget), `cores` (given), `cores_used`, `gb` and `reads`. A line with `part` is one command inside the step `of`. The court step does much of its work in
Python: those lines have `"part": "python"` and the function. `WORK/load.jsonl` has the load of the computer every 10 seconds. The runner prints the table at the end.

```bash
python test_local_reel.py              # a made-up film of 20 seconds and stand-ins for the slow steps: about three minutes
python test_local_reel.py --together   # groups beside each other: about two minutes with 2 cores, less with 3. scripts/gate.sh runs this when a branch changes scripts/highlights
```

`TEST_CORES` is the number of cores of a run in the test (2). `--together` shares them between its groups. Without it, 6 or more cores also show that the clips go on beside the cut.

**A fast reel in a folder that had a normal run.** A fast reel has no score. `run_make` puts the score files of the earlier run aside (`match/score-aside/`), so the fast reel is the same as in a new
folder, and the next normal run puts them back (`score_files_aside`). They are one set: when the folder has got newer score files in between, those stay and the older set goes away. This holds on Modal too.

**The last clip.** `render.py` draws a part from the clean file when the pictures that can be read there go on to the end of the part (`pictures_end`). It asks this of the file, not of the length that
the file states. Before 25 December 2026 a part that ended less than 0.1 s before the end of the file, as the last clip does, was drawn from the enlarged 1080p copy.

### The running score from a private module (`score_door.py`, 31 December 2026)

One command makes the reel with the running score in it. The program that counts the games from the film is not in this repository. The job knows one door to it, and it works the same without it.

**The request.** `"score_chain": {"form": "plain", "transport": "runner", "max_dollars": 8}`, for a whole film with `"plan": "points"`. Without the key nothing changes: no step, no file, no line of
`reel.json`. `form`: `plain` or `session`. `transport`: `anthropic` and `runner` pay for each call, so they need `max_dollars`, a number over 0 and at most 100, and the
form `plain`; `sub` never gets a key that pays. `runner` asks a job server of the owner's own, paid from prepaid credit.
A request that breaks one of these rules is refused before the first call. So is a phone's cut, a fast reel, an upload of more than one match, and another plan: their reel can never show the count.
A score that the request brings itself (`score_dir`), or one that is in the folder from an older engine, wins: the module is not asked.

**The module** is a folder with a program `entry.py`. The docstring of `score_door.py` has its six calls (`phase1`, `phase2`, `phase3`, `cost`, `check`, `sweep`) and the files that it writes. The variable
`KICKSMASH_SCORE_PAYLOAD` names the folder: on a Mac when `local_reel.py` starts, and for the cloud when `fastreel.py` is deployed or run. Then the folder is in one more image, at `/root/score`, and only the
three functions `score_phase1`, `score_phase2` and `score_rest` use that image. Without the variable each image is the one of before.

**What waits for what.**

| The module | Starts | Who waits for it |
| --- | --- | --- |
| `phase1` | with the job, before the exact court | the plan of the clips, when the point finder is ready: its `warm_up` counts as the one of the request. A `warm_up` in the request wins, and then nobody waits |
| `phase2` | after a good `phase1`, for it needs what that made | nobody, until the step "replays" |
| `phase3` | after a good `phase2`, when the clips, the names and the tracks are there. It gets the `point-finder.json` of this job | the score box |
| `cost` | after `phase3`, or after the phase that failed | `reel.json` |

The job waits for the module until `SCORE_WAIT` after its start (3 hours and 50 minutes) in the cloud. On a Mac there is no such limit, because the module and the steps wait for the same film; each phase has 6 hours.
There the module has half of the cores and of the memory for as long as phase 1 or 2 works.

**The money.** `max_dollars` is the limit of a work folder: all that was spent in `score/` counts, also by earlier runs. The same film uploaded again, or under another `out`, has a limit of its own.
One job at a time counts a film. The claim is in a `modal.Dict` (`kicksmash-score-claims`), under the film and under the folder; a second job hears no, and makes its reel without a box. A job that was killed
gives no sign of life any more: its phase stops by itself after 2 minutes, and the next job gets the claim after 7. In the cloud the folder is saved every 15 seconds while a phase works, once more at its end
or when it is cancelled, and a phase whose saves fail for 2 minutes stops. So the next start knows what was spent. On a Mac nothing is ever paid: `local_reel.py` refuses the transports `anthropic` and `runner`.

**The keys.** Each transport that pays has names of its own, and a call gets only those of the transport in its request. `anthropic`: `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`. `runner`: `RUNNER_WALLET_KEY` or
`RUNNER_WALLET_KEY_FILE` (the path of a file with the key), and `RUNNER_URL`, the address of the server. Only `check`, `phase1` and `phase2` get them; no other call and no call with `sub` gets any. In the cloud they come from the
secrets `anthropic-secret` and `runner-secret`, which `score_phase1` and `score_phase2` have. The address of the runner is in its secret and not in this repository. A deploy wants both secrets to exist, also when no request asks for `runner`.

**The saves.** The module has files open on the volume all the time while it works. The documentation of `modal.Volume` says that a reload fails then ("volume busy"), and says no such thing of a commit. So a commit
that ends in that error counts as a save: the log of the phase has one line at the first time and the numbers at the end, and `score.chain.saves` in `reel.json` has both numbers, `clean` and `open_files`, for the phases
that gave an answer. Any other error is a save that failed. A second net: the platform commits an attached volume by itself every few seconds, and once more when the container ends. No run has shown any of this yet. **The
first run in the cloud must show, from a second container, that a save in the middle of a phase is seen there.** Until then do not trust the limit over a restart. A volume knows no lock over machines, so the claim does that work.

**Its end.** When a phase is stopped, or its program dies, the job stops its process group and then calls `entry.py sweep`, which stops what has a session of its own. In the cloud `entry.py check` runs before
`phase1`: a machine that cannot do the work starts no phase. All lines of the check, also its warnings, are in the log of that machine.

**When it fails**, or when it is not there, the reel is made with no score box. A count shows only after three good phases. `reel.json` has the reason in `score.no_box`, one line in `fallbacks`
(`running score`: `no running score: <why>`), and in `score.chain` what the module says it used, also when it stopped half way: then with `"cut": true`. A count from an earlier run in the same folder is not used: it goes aside to
`match/score-count.before.json`. When the job ends, by itself or by an error, the module ends too. What it did so far stays in the folder `score/` beside `match/`, and the next start goes on from there.

### What a reel could not do (`missing.py`, 27 November 2026)

The owner: under every reel, fast and full, the match page says what the reel could not do, why, and what the player
can do differently the next time they film. `missing.missing_of` gives the codes, in one fixed order, each once, after
the plan (`run_make` in `modal/fastreel.py`); `reel.json` keeps them as `"missing"`, and the post of the finished reel
carries them. Kicksmash keeps them in the ready row's `note` (`{"noScore": ..., "missing": [...]}`, no new column) and
shows one row for each code in the fold "What this reel could not do": the thing, the reason, and one tip
(`MISSING_COPY` in `src/lib/domain/matchReel.ts`, the words in `reelMissing` in `messages/`; `/film` takes its tips
from the same words).

| Code | When the job sends it |
| --- | --- |
| `fast_by_design` | a fast reel: no score, no winner of each point, no numbers, no fastest shot |
| `no_score`, `few_points`, `no_winners` | a whole film: `honest.py`'s reason when the score stays out |
| `no_speed` | a whole film: no step measures the speed of a shot yet |
| `court_not_found`, `phone_moved` | `court_find.py` was not sure of the film's lines (`phone_moved`: its reason was `moved`), so the job took `courts/<place>.json` (`court_of`, `"source": "place"`) |
| `players_out_of_frame` | `fast_points.py` left a clip out (`held_share` under 0.25) or a close look out (`closeup.framed`): `points.json` `"left_out"` |
| `far_names_unsure` | a clip of the reel has `"far_named": false` in `clips.json` (`who.py`), or a player has no name in the whole reel (`"no_name"`) |
| `no_heart_rate` | no `hr.json` came with the upload |

The music and the crowd are the player's choices, never a thing missing. `test_missing.py` checks the list on plans
made by hand (`python3 scripts/highlights/test_missing.py`; `tests/reel-missing.test.ts` runs it in the unit suite).

The test of 27 November 2026 (the 40 GB film of 24 November, 88 minutes of 4K HEVC, a dry run): the sound was read
in 25 s and planned in 4 s, and gave the same 8 stretches (195 s) as the phone's code on the desk's own lists. The
step "clips" took 3.9 minutes in all. `who.py` was not sure of two names, so the run stopped at "players", as a
player's would; the answer went in `names-answer.json`, and the second run went on from the saved work and took 9
minutes (follow 305 s, replays 74 s, music and finish 102 s). `fast_points.py` left out two of the 8 stretches (the
first, with one near player, and the last); the reel has 6 points, 176 s, and `share.mp4`. `reel.json` says
`"why": "no_winners"` (113 points heard, 68 needed). Both runs together cost $1.28 on Modal's bill. The sheet of the
tall reel showed the opening, names and play in every clip, and two close looks after a point that missed their
player (an empty corner of the court): the reaction step is the weak part, not the stretches.

### The same reel from the whole film, by hand (`modal/fullclips.py`, 27 November 2026)

When a person chooses the stretches (the note desk, for a film whose job did not start), the clips are cut the same
way:

1. The sound of the film through `audio.js` gives the candidate points (88 minutes: 20 s on one machine).
2. One sheet of frames for each candidate (the serve, and eight views after the last sound), and a reader of the
   sheets says which candidates are points, who won, and who reacts. Choose the points with a clear reaction.
3. `modal run modal/fullclips.py --video uploads/<token>/video.mov --work <out>/work --stretches s.json` decodes each
   stretch from the camera file on its own machine and writes what the job's step "clips" writes.
4. `modal run --detach modal/fastreel.py --request req.json --dry` with `"out": "<out>"` makes the reel from them; look at its
   sheet, copy the files to `reels/<new token>/`, and post the reel through `/api/admin/match-reel`.

What the first one showed (the match of 24 November, 132 candidates between the warm-up and the second match):

- **The loudest "rally" of the film was two players who hit balls in a break.** The sound's best stretch (31 s, 19
  sounds) had half of the players outside the court. The phone's cut would have sent it, and the job would have
  drawn it. A candidate is a point only when a picture shows four players and a serve.
- **A copy of the stretches with `ffmpeg -c copy` is not a phone's cut.** A stretch that ends inside a group of
  pictures gives "Invalid data found" at each join; the machines of the step "clips" then count other pictures, and
  the job stops with "clean file 196.20 s, working copy 196.06 s". Decode each stretch from the camera file instead.
- **The sound finds too few points for a score.** The readers found 59 points in 99 candidates of the first match,
  whose 17 games need 68 points at the least; four games showed three points or fewer. A winner was read with a
  confidence of 0.7 or more for 16 of the 59. The servers came out in the right order for the nine games of the
  first set. So the full reel of that match has no score box, no numbers of the score engine and no fastest shot:
  a score needs every serve from the picture (`serve.py` on the whole film), not the sound's list.
- **A stretch can hold a break before its point** (27 November 2026, not fixed). The third stretch of the test reel
  starts about 20 s before play: the near pair stands behind the side glass, and the sound hears hits there. The
  clip shows about 16 s of empty court, and a replay was chosen in that break. `closeup.py` now keeps such a replay
  out (see "A close look is drawn only when its player is in it"), but the clip still starts too early.

## Every clip is a point, and it opens on the serve (`fast_points.py`, 27 November 2026)

The whole film of 27 November had three faults that the sound alone could not see:

- **A break as a "Long rally".** The far half was empty, and two players walked back and talked; the sound heard
  19 "hits". The check of the near pair let it through, because the pair walked into the picture.
- **A far serve cut off.** The far pair served while the near pair waited at the back glass, under the phone and out
  of the picture. The clip waited for a near player and began 2.7 s after the serve. A fast reel of the same match
  had the same fault (2.5 s).
- **A 40 s rally with all four players left out.** The tracker had named the near pair wrongly and held one player.

The tracker keeps a far player only when it is sure of the name, so it cannot say that a half is empty. The detector's
boxes of `match/kf` (3 a second) with `court.zone` can (`court_counts`). Measured on both films:

| | a player in each half | ball flights in 10 s | three whole players on court |
| --- | --- | --- | --- |
| the six points of the whole film | 87 to 100% | 8.2 to 21.6 | 70 to 100% |
| the break | 44% | 3.0 | |
| the fast reel's clip with the near pair cut off at the edges (25 November) | 91% | | 23% |

So a clip is a point with a player in each half for 70% of the rally and 5 flights in 10 s or more
(`not_a_point`). A near player whose box touches the left, right or bottom edge plays, but is not in the picture: the
"keep" rule for a clip that the tracker holds too little counts whole players only (80%). The clip opens 1.5 s before
the serve, and not before two players are on the court or the near pair is held (`first_on_court`). Tests:
`test_fast_points.py` (15 checks).

## The court finder (`court_find.py`, 27 November 2026)

A player puts the phone behind the back glass by hand, so its height, place and angle change every match. The court
lines therefore belong to the film, not to the club. `court_find.py` finds them from the film's frames and writes the
`court.json` that `court.py` reads, plus `H` (court metres to pixels, as in `court-H.json`), the camera and a
confidence. When it cannot be sure, it says "not sure" with a reason and writes no court.

```bash
python court_find.py 'match/kf/*.jpg' --out match/court.json --report match/court-find.json --debug match/court-find.jpg
python court_find.py --video film.mp4 --report r.json        # 27 frames read from the film by seeking
python -m unittest scripts/highlights/test_court_find.py      # 107 tests, about 16 minutes (numpy, scipy, opencv)
python scripts/highlights/test_film_clips.py                  # the cut of the clips, about 45 s (numpy and an ffmpeg with zscale; without them, only the first part)
python scripts/highlights/test_reel_colour.py                 # the colours of a clip, about a minute (numpy, opencv, an ffmpeg with zscale, HL_HOME with fonts/)
```

**In the reel job** (`fastreel.py` `court_of`, right after the step "clips"). `match/court-source.json` says which court the job took and why:

The step `court_exact` is built into `fastreel.py` and tested on the Mac, with the real tool on real films. **It has not run on Modal, and it is not deployed.**

1. **`request`**: a court in the start request wins (a person drew it). No tool runs. It never counts as exact.
2. **`found`, `"accuracy": "exact"`**: a whole film only. `court_exact` measures the camera on the film itself (`find_court_exact`) on its own machine. It
   gives the tool the frames that `film_report.py` picks on the Mac: 27 frames of the longest steady run (`film_report.exact_frames`, one function for both). With other
   frames the tool can leave out other times (405 s of IMG_7826) or refuse the film (IMG_7788). The film's single frames are read once: the steady check keeps each whole
   frame (`court_find.kept_frame`, about 8 MB each, not below 15 GB of free disk, not for a full-range film), the drift track crops the same ones, and the folder then goes away. The step starts beside the step "clips", and `court_of` waits for it for 40 minutes at the
   most (`EXACT_WAIT`), then cancels it. `match/court.json` is then the exact file, with its drift track and its stated error. `match/court-exact.json` keeps the report.
3. **`found`, `"accuracy": "coarse"`**: the exact court was refused, failed or gave no answer in time, or the film is a phone's cut. The finder then reads the
   frames in `match/kf/` (about 20 s). `"exact": {"status", "why"}` says why the exact court is not there. A phone's cut has no film time, and a
   drift track counts in film time.
4. **`place`**: the finder is not sure, so `courts/<place>.json` from the store, and the reel says so (`court_not_found`, or `phone_moved` for the
   reason `moved`). A store's court that is exact is exact for another film, so it counts as coarse here (`not_exact_here`,
   as for a court in the request).

With none of them, the job stops with the finder's reason. A second run keeps the choice of the first. A found court also gives its floor map to
`match/court-H.json`. `match/court-find.json` and `match/court-find.jpg` show what the finder saw; they are not there when the exact court
wins, because the finder then does not run.

How it works (all pixels of a 1920x1080 picture):

1. **Backgrounds.** The film in three parts; each part gives the median of up to 15 of its frames, the whole film the
   median of up to 25. The players move and the lines do not, so the players vanish.
2. **Three white lines.** A white top-hat of the brightness where the colour is pale, then Hough and a fit to the
   middle of the line in each column: the near service line (court Y 3.05 m), the centre line up from its T (X 5 m),
   and the net's white band (Y 10 m, 0.92 m at the posts): the flat white line with the most white on both sides of
   the centre line. A run along the band often goes on past a post (the rail of the side wall, the next court's net),
   so it is scored only as far as it reaches on both sides.
3. **The camera.** The three lines leave two numbers open, the focal length and the tilt: from a phone in the middle
   of the glass, the plane of the centre line holds the camera's own axis, so the centre line cannot give the tilt.
   A grid of both gives one camera each in closed form, and the side walls decide: the camera whose two wall feet lie
   on colour edges with the floor's colour inside wins. A least-squares fit of eight numbers (focal length, place,
   three angles, one lens bend) and the net's sag then takes every line, the walls too, and the far service line
   where it is seen through the net.
   **A second look** (`find_court`). The net's foot must stand on the floor's colour. A worn floor is sandy near the phone and clean at the net, so under
   some light the foot is not found that way. When the first look at the whole film gives no sure court (and not because the phone moved), all of it is read
   once more, and there the floor may change on its way from the service line to the net: slowly, in no step of more than 27% of the whole change
   (`FLOOR_STEP`; a share, so the light and the size of the picture do not count). That court counts only when it passes every check below, and
   `floor_followed` says that it was so. A film that the first look is sure of never gets a second one.
4. **The checks.** Line error (all lines 4 px RMS or less, each line 7 px or less); both walls found; the far
   service line where the camera puts it, when the band does not hide it; no second court that fits nearly as well;
   a phone's camera (focal length 500 to 2400 px, 0.4 to 4.5 m high, up to 4 m behind the glass, roll 8° or less);
   each part's court within 40 px of the whole film's. And the phone did not move: the three parts' pictures,
   phase-correlated, within 8 px.

**Who reads a court** (`court_file.py`, 23 December 2026). Every file here reads `court.json` through `load_court` or
`court_find.load_camera(path, t, need_exact)`. The court says `accuracy`: `exact` (`court_find.py --exact`, with the
error `accuracy_px` and the stated spread) or `coarse` (this finder alone, or the fallback of `film_report.py`; its
confidence is 0.3 at the most). A coarse court gives no 3D ball and no ball speed. A court with a `drift` track has a
camera for a film time and none where the phone was knocked or slid (`no_camera_s`) or outside `usable_s`. A drift
block also says how the focal length changed (`f_scale`, a warm lens) and, after a slide, which of `cameras` it turns
(`cam`); `pieces` says how well each piece's lines agree. A piece is 90 s at the least (four samples of 30 s, two blocks of two): one block says
where the phone was, only a second one says that it stood still. `exact` is a promise on the court floor: every painted line lies, across
itself, within 2.5 cm (half its width) of where the camera puts it, a small slide of the phone that nobody saw included. What that
is in px follows from the film's own camera, so it holds for any lens and place. A far line is a blur of 5 to 6 px in a 4K film with
1 px of paint in it: there the promise is 2.6 px, half of that blur, and the cm are more (14 to 23 on four films). Each piece states its error:
`err_cm` at `err_at` (the worst painted line whose paint can be seen), `err_lines` (cm for each painted line), `err_floor` (cm along X
and along Y at the places of `err_floor_at`), and `err_px` (the worst place of any court line, any direction, px at 4K; it has
no limit of its own). `court_file.error_px(doc, t)` and `court_file.floor_error(doc, x, y, t)` read them for a film time.

**A line call uses the bound, never the measured agreement.** The bound is `err_px`, `err_cm`, `err_lines`, `err_floor`: how far off the court may be.
`rms_px` and `near_px` (0.2 to 1 px) only say how well the tracked points lie on the camera, and a slide of the phone can hide behind them. A call of a ball in
or out asks `floor_error` for the ball's place and film time: the second number (Y) at a service line, the first (X) at the centre line. That is the
court's part only; the ball's own error comes on top. When `floor_error` raises, there is no call: no camera
at that time, a place outside the court, or one that the picture does not show (`null` in `err_floor`). The report (`film_report.py`) gives both
numbers with their meaning; the margin of a stats tile stands on the bound (`score_bridge._floor_error`).

The points, tracks and ball files of a reel folder count in clip time: `court_file.film_clock` turns that into film time
(`stretches.json`, `film.json`). An older file has none of these fields and is read as before.

**A tile that reads the court needs an exact court** (the owner's rule: only numbers that are known to be accurate go on the card; a missing tile is fine). That is
"Fastest hit", "Most distance covered", "Top court sprint", "Most time at net" and "Most time at back". A coarse court, a court drawn by hand, a court in the request, the
store's court of a place and an exact court for another picture size than that of the tracks (1920x1080) give none of them. **A track file of another picture size than 1920x1080 is
refused** (`the court is for another picture size`): the boxes are never scaled. That is a refusal, not a guess. The tiles of the score (serve points, longest and
average rally, tie-break) read no court. The time at the net, the metres and the shots of option2c name no film time and no place, so they are not on the card.

- **Metres and sprints** come only from the times and places that the court file covers, and never across a time or a place that it does not cover
  (`score_bridge._compute_track_movement_stats`).
- **The time in which the tracker does not hold a player counts.** All four players are in every clip of a match, so the base of each share is the whole time of the clips
  (`score_bridge._clip_seconds`), not the time that the tracker holds the player. The time that it misses is left-out time for the metres and "not sure" time for the zones.
  The clip time is `frames / fps` in `tracks/cN.json`; a clip of `stretches.json` without a track file counts in full. Held time is counted in steps of 0.25 s: a step with a
  sighting of the player is held, a step without one is not, however short the gap. When a length is not known, or a frame number does not fit it (outside the pictures, not rising,
  twice the same), there is no distance tile and no zone tile. With the far names (below) the tracker holds a player of IMG_7788 for 83 to 95% of the time (25 to 59% before), and of
  IMG_7705 for 43 to 99% (two players wear black there and get no name at the far end). **Neither film gets a distance or a zone tile yet**: `tiles_absent` says why.
- **A near player whom the picture does not show is "at back" only when the film proves it** (`score_bridge._hidden_is_back`, `court_file.hidden_depth`). The camera of that film time says
  how far the near floor goes that the picture does not show. When all of it, plus the largest error that the court states at the depth where it ends, is behind the line of the back zone (3.8 m from
  the near glass), the time counts as "at back". This is so for a box that the lower edge cuts (only the floor under the lower edge counts then), and for a hole between two boxes that touch the side or
  the lower edge of the picture, when no near person without a name is there. That time gives a zone and nothing else: it stays left out for the metres, and has no speed.
  - **Which end is the near one comes from the camera's place in the court file** (`court_file.near_end`): within 0.5 m of a back glass, or behind it. A camera at another place has no edge rule, and
    `tiles_absent` says `the camera is not at a back glass, …`. The same film with its court turned by 180 degrees gives the same tiles.
  - A box that a side edge and the lower edge both cut (`corner`) is a side case: the feet can be at any hidden place. The upper edge counts too: a camera that looks down can hide floor near the net.
  - A box that only the upper edge cuts (`top`) has its feet in the picture. It is no way out of the picture (`court_file.FEET_CUT`): a hole between two such boxes is a plain hole and gives
    no time "at back", and the looser pose rule for a player at the edge does not hold for it.
  - No error is borrowed: where the court states none at that depth, the answer is "not sure". Only the outermost columns, where the picture ends, can be without one.
  - On both films the floor under the lower edge ends at 2.55 and 2.65 m, so a cut box counts. The floor beside the picture goes to 4.20 and 4.45 m at the side walls, so **a hole at the side of the
    picture is not proven on these two films** and stays "not sure".
- **The readings of the feet must agree** (`score_bridge._feet_jump`). The court file states the error of the camera, not the error of a box. The tracker reads a box from the detector and from the pose in turn. On a far
  player the two lower edges are 4 to 5 px apart, which is 0.6 m of floor. When the net or a partner hides the feet, the edge jumps by 1 to 2 m: that gave a sprint of 16.2 km/h on the card of IMG_7788
  for a player who stood still. So each reading is compared with the ones before and after it. More than 0.5 m (`FEET_AGREE_M`) in a step of 0.25 s: that step gives no metres and no speed, and its time is left-out
  time. 0.5 m is the error at which `player_movement_stats` reaches its limit of 10%. For the zones the same holds: the time of a step whose readings are more than 0.5 m apart, or that has one reading alone, is "not sure" time for both
  zone tiles, however far the place is from a zone line. (A band of half the distance was tried first. A step can hold three readings of one kind and one of the other, and the second review of 24 December 2026
  made a wrong "46% Most time at net" from that.) Readings that agree within 0.5 m make the band at the zone line as wide as their distance. The
  near end keeps about 90% of its places, the far end 18 to 24%: **a far player gives hardly any metres, sprint or sure zone time yet.** And while the zone of one player is not sure for most of the time, no player gets
  that zone tile (the bound of `_most_zone`, below). The zone tiles need far feet that agree; that is the next work on the tracker.
  **This rule never makes a number better.** The metres, the seconds and the speeds are the smaller ones, and the margin is the larger one, of the numbers with and without those readings. A player must pass each
  limit both ways. `test_score_bridge.py` compares both for every folder that it makes and for the real tracks of the two films.
- **The sprint tile needs a clear lead** (`score_bridge._top_sprint`). It shows only when (1) the player is 10% or more ahead of the fastest that anybody else can be, at any place, also a player who was dropped, and also in a run that is too short to smooth or at the end of a run (`peak_all_ms`); (2) the
  two readings of the feet, the box of the detector and the pose, give that step the same speed within 10%, and so does the fastest step before the doubtful readings were left out; and (3) the step is
  between two places that are both smoothed, so a piece of three places (0.25 s each) or fewer gives no speed. `tracks/cN.json` says with `det_every` which boxes are the detector's; an older file does not, and gives
  no sprint tile. **Neither of the two films gets a sprint tile now.** One earlier sprint read 17.3 km/h by one reading and 11.8 km/h by the other.
- **A box with a weak pose or no clear shirt at the edge of the picture** (`zone_only` of a player in `tracks/cN.json`) gives no place. It is "at back" only when its lower edge is behind the line by 1.0 m or more.
- **No clock is guessed.** A track file whose `fps` is missing, 0, negative or no number, or whose `t0` is no number, gives no sprint, no distance and no zone tile. Only a missing `t0` is 0.
- **The metres that are left out count as error**, one for one, with the margin of the metres, in the same limit of 10% (`score_bridge._most_distance`). They are the
  larger of two estimates: the share of the player's time at places that are not covered, without a camera or without the tracker, and the share of the player's path there.
- **The player with the most decides.** "Most distance covered" goes to the longest whole path, with the part that is left out in it (at the player's mean speed). A player who
  is over the limit, or was dropped for any reason, has no known path. Such a player blocks the tile when the longest path that is possible reaches the metres on it: the
  covered metres, raised by their margin, plus all other time (places that are not covered, no camera, no sighting) at 9.5 m/s, the fastest run that the numbers believe. The metres
  at a place that is not covered do not count as measured, because a box that the picture cuts makes them too short. The two zone tiles do the same with the largest share
  that is possible: all the time that is not sure is then in that zone. So another player takes the distance tile only when the first one cannot have the most.
- **The zone tiles have a bound too** (`score_bridge._most_zone`). A player's time is not sure when the player can stand on the other side of the zone line (3.2 m from
  the net for the net zone, 6.2 m for the back): nearer to the line than the stated error at that place, or, at a place that is not covered, nearer than 1.0 m. **The 1.0 m is a
  guess; nobody measured it.** Time without a camera or without the tracker is not sure either. The tile shows when 10% of the time at the most is not sure; the number on it is the share of the
  time with a place.
- **The sprint and the fastest hit are events, not shares.** A measured sprint at covered places is true by itself, though the same player can have a faster one that the tracker missed. The same is true of a hit. So the
  time that the tracker misses does not take these two tiles away.

Known limits of these tiles:

- **Feet that stay hidden.** `_feet_jump` sees an edge that jumps. It does not see feet that the net or a partner hides in every picture in the same way: the place is then steady and wrong.
- **An edge that rises smoothly.** When the lower edge of the box and the pose rise together (a jump of the player, a partner who steps in front of the shins), the feet seem to run away from the camera. The second review made
  a "15.3 km/h Top court sprint" of a player who stood still, with 120 px in 0.8 s. No film has such a tile today. A check of the box height against the lower edge would see it; it is not built.
- **Short exchanges of names add metres.** The guard lets an exchange under about half a second through. Three of them added 4 m in the review and turned "Most distance covered" between two players who were 3 m apart.
- **Two shirts of one colour, one light and one dark, in sun and shade.** When the light turns their order round at the far end, the guard takes right names and keeps exchanged ones. Not seen on the 12 clips.
- **The last metre at the far glass.** A spectator 0.1 to 0.5 m behind the far glass whose box reaches 6 to 8 px under the shoes counts as on the court. And a real player in the last 1.2 m before the far glass is not
  proven on the court by that sample (the 5 px of `FEET_PX`); a track needs half of its samples.
- **Smaller ones, from the same review** (24 December 2026, second round): `near_end` does not look at where the camera stands along the width of the court;
  `_hidden_is_back` accepts an outermost column without a stated error; `tiles_absent` does not say `NO_END` for a player who leaves a side-glass picture only at its side; `look_guard.breaks` marks the end of a close
  stretch and not its start, and a hole of exactly 12 frames is no break; six equal values of ten give the guard a noise of 0.
- **`court.json` does not name its film.** A court that somebody copies by hand from another film into a match folder can give a wrong tile. The job itself marks a court from the
  request or the store as coarse, so it gives no tile.
- **A player who runs much faster in the time that the tracker misses than in the time that it sees** can still pass the 10% limit, because that time counts at the player's mean speed.
  Example: 1 m/s for 27.6 s that it sees and 8.5 m/s for 2.4 s that it misses is 48 m, and the tile says 26 m. The distance tile is off on the two real films.
- **`_most_zone` trusts `zones_pct`** of a caller that does not take it from `_compute_track_movement_stats`: it does not check that the three zones add up to 100%.
- **A stray track without a name** (an id that `match-1.json` does not have) blocks the distance tile and can block the zone tiles. That is the safe side.

**Why a tile is not there:** `match/score.json` has `"tiles_absent"` with one short reason for each of those five tiles: `no 3D ball`, `court not exact`,
`no camera at that time`, `place not covered`, `margin over the limit`, `zone not sure`, `another player can be as fast`, `the box and the pose do not agree on the sprint`, `tracker held the player for 25% of the time: Ana`, `the zone of the player is known for 84% of the time: Ana`, `the length of a clip is not known`, a broken file (`match-1.json` too) or number, or why there is no card or no such number. A malformed
file never stops the card. `court-source.json` then says why the court is not exact.

**The "Fastest hit" tile** (`score_bridge._compute_hardest_shot`) needs all of this: an exact court, a shot of the 3D ball (`ball3d/summary.json`), a camera
at the film time of that shot, a stated error at the two places where the flight starts and ends, and a 3D ball that was solved with that same camera (its place, angles, focal length, lens bend and picture size). Its
margin is the ball's own part plus the court's part, 10% at the most. No other court and no other ball gives a speed. The 2D ball on the floor plane is out: with the
exact cameras of four films, a drive of 100 km/h that flies 1 m over the floor reads 184 to 234 km/h there. **The Modal job has no 3D ball step yet, so
its card shows no "Fastest hit" today, also on an exact court** (`missing.py` says `no_speed`). `local_finish.py` has that step.

**Open on the exact court** (review of 23 December 2026, in this order):

- A slide of the phone under about 1 cm can pass for a turn. The stated error holds what it does to the near lines (1 to 2 cm), so
  a ball within that of a near line is not to be called on it.
- A film under 4K is measured to half a pixel of its own. On drawn 1920 px films four of seven phones are exact, on 1280 px films one. No film is refused for its
  width: the limits follow the film's size, and the checks say if it is good enough. A real film of 1920 px at 30 fps from a low camera is exact in daylight (2.2 cm).
  Drawn films under 1216 px are never exact. When the exact court of a film of 1920 px or less is not sure, `film_report.py` gives the coarse court and its verdict as it
  does without the exact one, and a note says why (`exact_not_sure`).
- **The net's band can hide the far service line**: from about 2.0 to 2.3 m at the back glass it does so, from wall to wall or in part, and the white stripe found
  there is the band's own. The camera decides that, not the samples (`band_hides`). On a film of 1920 px or less a first look with such samples in it does not
  pass. When no steady stretch gives a camera, a second look goes over them without the samples on the band (`off_the_band`). That line then says nothing, so other things must: at least two of the far wall's foot and the two far
  corners are seen (`EX_FAR_END`), the court comes out within 10 cm of the book's length (`EX_LENGTH`), and no white line lies on the floor beside the band,
  over it or through the mesh under it (`open_line`: against the paint and the floor of the same picture; a picture that cannot show such a line is refused).
  A line painted elsewhere behind the band is not seen by that check, and no picture can show it: that zone is about 1.9 m deep on a drawn film of 1920 px and 2.3 m on a
  real one. So the court file states no error there (`court_file.floor_error` raises `CourtError`), and `hidden_floor` says from where to where it goes and how deep it is
  (when the phone moved: the part that no camera of the film sees; `floor_error` with a time says it for that time).
  The drift track does not follow the band. A line that should lie in the open and is not found is "not sure".
- **On a film wider than 1920 px whose first look passes, the band can still be read as the far service line** (two stored films, phones at 2.0 and 2.2 m): their
  courts stay as they are, with an error stated for that line, so a call at the far service line of such a film has no ground. `EX_BEFORE_PX` is the switch. On
  the parts of those two films `open_line` gives up to 0.8 (worn floors), so with the switch off they could lose their exact court.
- **Yellow lamps.** Painted lines are measured in brightness (`_gray`), not the lowest colour channel, so white paint under yellow lamps stays bright against the floor
  and the drift track holds after dusk. The rough finder (`white_map`) keeps its default saturation limit (`PALE_S = 110`) so pale coloured lines on the floor are not
  taken for the service line; when a new fit after a slide (`refit`) finds no rough court at 110, it tries once more at 150 (`PALE_S_WARM`) for paint tinted by yellow
  lamps. Measuring in brightness means a bright coloured stripe (yellow or sand, about 5 cm wide) that touches a painted line can pull the fitted camera up to about
  2.2 cm on drawn courts while the stated error is about 1.3 cm (inside the 2.5 cm promise; 7 cm and wider is refused).
- The rough finder does not find a court from the side ("no centre line"), so such a film gets no exact camera, though the exact fit
  itself is right there (`test_court_find.AnyPhone`).
- A slide so large that the film's parts give different rough courts is "moved", and the exact fit does not start.
- The new fit after a slide has been tested on drawn films only: no real film with a slide has shown it yet.
- The rough court is a witness only as far as it is good (`rough_fit`): the exact camera may lie three times as far off the lines that the
  rough court saw as that court itself does. Right cameras lie 1.0 to 2.5 times as far, the nearest wrong one that every other check
  accepts 4.3 times. A rough court with much noise would let a wrong camera pass that way (its walls 50 cm off, 150 px at 4K), so each line on
  the floor is a witness by itself (`rough_lines`): the mean of its samples may lie 15 cm across the line at the most (or 3 px at 1920, where the
  picture cannot show 15 cm). Right cameras: walls 3 to 11 cm, the net's foot up to 14 cm (2 px) on four films. A court up to 30 cm
  off in its width, 15 cm at each wall, still passes a rough court with 1 px of noise or more (up to 54 px at 4K off, drawn phones). So does
  a court 50 cm too short (the net's foot lies 23 cm off, but under 3 px), and a court that tapers 10 cm with opposite signs along a wall
  (the mean of the samples cancels): up to 82 px at 4K or 53 cm on the floor, on drawn features only. On rendered pictures with an edge
  beside the wall the fit came back to 2 to 6 cm, and 50 cm was refused.
  A mistake that both courts share is not seen: a painted court that is not 10 by 20 m (35 cm too narrow, 50 cm too
  short) gives one consistent wrong camera. Its lines are still where the picture has them; its metres are 2 to 4% off.
- IMG_7679 is exact since that check (it was refused for a distance on the floor far from any line that the rough court saw). No real film
  is left that this finder has not been built or checked on: the next film is the first true test.
- One corner is enough for the court's width (`exact_judge`).

Reason codes: `lines_not_found`, `walls_not_found`, `fit_poor`, `camera_implausible`, `moved` (the player tip "do
not move the phone"), `too_few_frames` (fewer than 9).

### Measured on the stored films

Three films with a court drawn by hand: film 1 (`match1`, 1x lens low on the glass; the numbers in `court.py`),
film 2 (`match2`, wide lens higher up; `court.json` and eight measured points in `camera-points.json`), film 3
(`match3`, wide lens; `courts/<place>.json`; the clips and the whole film are the same recording: their pictures
match to 0.07 px). 23, 46 and 45 frames; about 20 s for each film on one machine.

| | film 1 | film 2 | film 3 |
| --- | --- | --- | --- |
| camera found | f 853 px, 1.30 m high, at the glass, tilt 5.7° | f 823 px, 2.35 m, 0.1 m in front, 19.4° | f 884 px, 2.36 m, 0.2 m behind, 19.9° |
| line error (RMS) | 2.0 px | 1.5 px | 1.3 px |
| net's foot `NET_FOOT_Y`, against the hand | -5 px | -3 px | +8 px |
| posts | 24, 27 px | 6, 16 px | 11, 11 px |
| near side walls (mean distance) | 1.3, 1.1 px | 0.4, 4.5 px | 15, 16 px |
| far glass line, far corners | 10 px; 12, 16 px | 0 px; 19, 50 px | 4 px; 38, 61 px |
| `court.zone` changed on the stored sightings | (none stored) | 93 of 15,074 (0.6%) | 49 of 4,338 detections (1.1%) |
| serve depth (`pose_serve`) changed | | 12 of 8,116 near boxes | 1 of 1,124 near boxes |

The hand courts are not the truth, and where the two disagree the picture sides with the finder:

- Film 2's eight measured points: the finder's camera is 1.3 to 5.3 px from seven of them. The eighth, the net's
  foot at the right post, is 20 px off: the point was taken at the post's middle, and the court's corner (where the
  wall's foot meets the net's line) is about 10 px inside it. A camera fitted to the eight points (5.1 px RMS) puts
  the far corners at x 761 and 1188: the finder has 759 and 1180, the hand court 740 and 1230.
- Film 3's hand court does not come from one camera: a camera fitted to its corners misses them by up to 28 px. Its
  side lines run along the glass about 15 px outside the floor; 36 of its 49 zone changes are near → None at a wall.
- Film 1's posts: the hand court has the posts' middles, the finder the court's corners. Film 1 is the hard case:
  from a low phone the walls are almost flat in the picture, so the focal length is the least sure number, and the
  parts' courts differ by up to 24 px at the posts.

`serve.py`'s own depth numbers (705, 770, 546, 530) are pixels of the first film and do not read `court.json`.

### How often it says "not sure"

- The full frame sets (above, and film 2's 12 frames of 4K): 5 of 5 sure.
- Twelve smaller sets of 12 to 15 frames (the first and the last frames of each film, and two random picks): 11
  sure, each within 1 to 8 px of its film's full-set court; 1 not sure (film 1, `fit_poor`: its parts' courts 47 px
  apart).
- One frame: `too_few_frames`, 6 of 6. Before that rule one frame of film 1 gave a "sure" court 49 px off: a single
  picture keeps its players, and no part of the film checks another.
- Made-up cases: film 2 with the phone moved by 29 px and turned 0.6° after the middle: `moved` (38 px); the
  clips of film 3 joined to film 1: `moved`; the top of the picture only: `lines_not_found`.
- The films that did not move: 0.3 to 1.2 px between the parts' pictures. Film 3's picture sank 3.7 px over its 3
  minutes of clips (the phone sagging), under the limit of 8 px.

The report's `reason` picks the player's tip: `moved` "do not move the phone"; `lines_not_found` and
`walls_not_found` "the near service line, the net and both side walls in the picture"; the others "a person draws
the lines". Look at `court-find.jpg` (red: the floor lines, yellow: the net's band) on the job's sheet.

## The sound as a second witness (`sound_witness.py`, 24 December 2026)

The ball finder (`ball_exact.py`) finds contacts in the pictures. `sound_witness.py` holds them against the sound of the same film.
It reads no picture. It needs ffmpeg and a python with numpy (the system `python3` of the Mac has none). The place of the phone comes from the court file.

```bash
~/kicksmash/venv/bin/python sound_witness.py --film IN.MOV --court court.json --finder finder.json --out witness.json [--spans t0-t1,...]
~/kicksmash/venv/bin/python test_sound_witness.py       # ok 130 checks (made sounds only; FFMPEG=/path when ffmpeg is not on the PATH)
```

It takes about 1 second for one minute of sound (one processor, 0.6 GB). The top of the file says what each field means.

**What "heard" supports.** A sudden sound came from about this distance within the window of this contact's time. So **a contact happened there**.
It does **not** say which kind: racket, glass, fence and floor can all make it. A ball on the glass at the phone is as loud as a racket.
Multiply the odds of "a contact happened here" by `factor_any_contact` (or by its careful end), and use it for nothing else.

**What it says.** For each contact: heard or not, the delay against distance / speed of sound, and that factor. For each stretch between
two contacts: the sounds that no contact explains, each with the chance that it is a missed racket hit, and the possible echoes. All
chances are counts of ONE film (IMG_7826). They stand in one table (`CAL`), with their base. `base_small` marks a base under 30.

**Measured on the even points of that film** (table from the odd ones; truth: racket contacts of the finder, 0.95 or more). The echo rule and
the late window were chosen with both halves known, so only the near row is a held-back result:

| | near half | far half |
|---|---|---|
| hits that are heard (3 dB or more), not only as a possible echo | 23 of 30 | 32 of 36 |
| a random window in a rally, away from the known hits, holds a sound of 12 dB or more | 0.002 | 0.009 |
| heard hits that lift a contact of 0.97 to 0.99 / to 0.999 | 23 / 18 of 23 | 29 / 8 of 34 |
| the same with the careful factor | 20 / 9 of 23 | 17 / 0 of 34 |

- **A possible echo confirms nothing.** A sound 0.12 s or less after one that is as loud or louder gets no lift (`maybe_echo`).
- **The time of a far contact is confirmed only roughly.** Its window is 72 ms wide. A far contact that is 40 ms wrong is still heard in
  about half of the cases, by the sound of the true one.
- **Silence proves little.** Of 14 hits that the finder missed, 5 make no sound of 3 dB and 2 look like an echo. So a silent stretch is not an
  empty one (`miss_p`).
- **A stretch with a sound that nothing explains is never empty** (`heard`). One with only possible echoes says `echoes`.
- **The near glass sounds as loud as a racket.** 13 of 13 balls on it were heard. `like_glass` is a weak hint: its limits were chosen with these 13 in sight.
- **A far hit is often heard by its echo.** The roof and the far glass send the sound back up to 60 ms late (`path`: `late`).
- **`half_by_delay` repeats the place of the finder.** It uses the sound that was matched by that place, so it cannot correct a wrong half. The output says so itself: `independent: false` in each `half_by_delay`, and `half_by_delay_means` at the top.
- **Near and far are seen from the camera**, on either back wall. For a camera that is not at a back wall the numbers of the table are `None`.
- **The end of play cannot be read from the sound.** The file does not try.

**Not known.** Another club, another phone, music, wind, a phone in another place. On three other films there are only 12 seconds each,
with no labels. Make new counts before a rule trusts these numbers on another film.

## The point finder: every point from one low-rate read (`point_finder.py`, 25 December 2026)

The sound plan (`film_plan.js`) misses most points of a film. `point_finder.py` also looks at the picture. No person gives it anything.
It writes the points (serve, end, a confidence for each), what is not play (warm-up, breaks, no camera), and the best long rallies for a reel.

**It is in the reel job behind a switch, and the switch is off.** `"plan": "points"` in the start request turns it on (below). It was taught on three films (IMG_7826, IMG_7788 and IMG_7679).
The clean test is a film, or a part of one, that nobody used while the method was made. `point_finder_rules.py`, `score_readers.py` and `point_finder_model.json` must be beside `point_finder.py`.

```bash
~/kicksmash/venv/bin/python point_finder.py IN.MOV court.json points.json --detector yolox_s.onnx [--looked seen.json] [--wrap "a lock command"] [--procs 3] [--read-threads 4] [--ball [--ball-limit 16]] [--times [--times-limit 20] [--times-procs 4]]
~/kicksmash/venv/bin/python test_point_finder.py        # ok 502 checks (made-up pictures and sounds; no film, no detector)
python3 -I test_point_finder_rules.py                   # ok 185 checks (standard library only: tests/point-finder.test.ts runs them in CI)
python3 -I test_score_readers.py                        # ok 13 checks (the same)
~/kicksmash/venv/bin/python -I test_ball_joins.py       # ok 95 checks (made-up balls and one drawn film; without numpy the 82 of the rules of play)
python3 -I test_rally_times.py                         # ok 318 checks (made-up balls; standard library only)
```

`--looked` keeps what the pictures show. A second run with the same file does not read the film again and takes 15 seconds.
The file also holds the colours of each body (hair, shirt, shorts, legs). The finder does not use them. They cost 0.4 to 0.8 ms a picture.
A whole 4K film of 46 GB took 9.5 minutes and 1.1 GB of memory, with 2 threads on a busy Mac.
`--procs N` finds the bodies in N processes at once, each with its own detector and `--threads` threads. The film is still read once, by one ffmpeg, and the answer is the same.
The default is one process. The film is read only when every process has loaded its detector. A process that dies, fails or hangs, at the start, at a picture or at the end,
stops the run with an error, and no file is written: run it again, or with `--procs 1`. SIGTERM stops the tool as Ctrl-C does (exit code 143). When the tool itself is killed, its processes end by themselves.
With `--wrap` that one read is cut into pieces of 6 minutes of film, one after the other, so that no read holds the lock for long (`in_pieces`). `ffprobe` waits for the lock too: a stop gives it 5 seconds to give the lock back, and with `--wrap`
an `ffprobe` that fails stops the tool with an error. The answer is the same:
on 20 minutes of a 4K film the four pieces held the lock for 59, 53, 52 and 17 seconds on a busy Mac, and every picture, box, colour and point was equal to those of one read.
`--threads` also caps the threads of numpy in each process. In `peak_gb`, `ffmpeg` is the read of the film and `workers` is all these processes together.
With several processes the read takes the time, so give ffmpeg more threads (`--read-threads`). On a busy Mac (16 cores, load 20) the pictures of that film took 276 s with one process
and 4 threads, and 196 s with `--procs 3 --threads 2 --read-threads 4` (1.2 GB for all processes together). On the Mac: `POINT_PROCS=3 POINT_THREADS=2 POINT_READ_THREADS=4`.
Another number of `--threads` can change the last digit of a box (0.01 pixel). The number of processes changes nothing.
The top of the file has the method. It reads the key frames of the 4K film (about one a second) at 1280 px wide, and the sound.

**In the reel job** (`"plan": "points"`, a whole film only; `whole_film` in `modal/fastreel.py`):

- The step "clips" waits for the exact court, then runs the point finder (`film_points`). It takes the 8 best rallies by the length that the ball proves (`proved`, see `--times`), then by score (length times sureness),
  200 s at most, in the order of the film. A clip is the finder's own clip: 2 s before the found serve to 3 s after the found dead ball. That end is usually 0.1 to 0.8 s late on the films it knows,
  so the clip ends about 3.5 s after the ball is dead. Do not add seconds to it.
  The length in the score is the sure one (`sure_s`): the end that pays most by the odds of play and of an end alone. The lift that every moment of play gets when the points are
  chosen (`bias`) is left out there; the end is at least 3 s after the serve. A short rally whose end was found late does not lead the reel then.
- A clip that cannot be right is left out, and the good ones stay: a time that is not a number, times in the wrong order, a rally outside the film, a clip longer than 200 s,
  or a rally at the same time as a better one. A clip that only hangs over the start or the end of the film is cut there. `"bad_clips"` in `match/film-plan.json` and in the
  job's clock says which and why.
- `match/plan-points.json` gives `fast_points.py` the serve and the dead ball of each clip. No check of the sound or of the picture drops such a clip. `points_file` writes it,
  takes it away, and commits it to the volume at once. It does so again when a work folder has its clips already: the file is there only when the switch is on now
  **and** the clips are the finder's.
- A planned clip never shows "Point 6": the job knows the number of the clip in the reel, not the number of the point in the match.
- Its title is "Long rally" from 20 s on, and the rule of `rally_rank.py` checks that. It never says a number of seconds, because the found end can be 5 s late
  on a film that the finder does not know, also when it is 0.79 sure of it. A shorter rally has no title.
- No exact court (its report must say `"status": "ok"`), a strange film, no sure rally, no usable clip, an error of the finder, or no answer in 190 minutes (`POINTS_WAIT`: 40, 60 for the ball in the pauses and 90 for the times of the rallies; its
  machine then stops): the job uses the sound plan as before. `"plan": {"asked", "used", "why"}` in the job's result and in `reel.json` says so. It is read from the volume, and
  there is a `"why"` each time the finder's plan was asked for and not used. Clips that were cut before with the sound plan are kept: `"why": "clips_kept: ..."`.
- **The ball in the pauses** (29 December 2026). The finder runs with `--ball --ball-limit 16` (`BALL_PAUSES`); there is no switch. The limit is a stop for a strange film: the finder asks about every pause that is worth it. Of a 4K film it asks about 8 at most (`rally_times.BIG_MOST`). `"plan"` in `reel.json` has `"ball": {"limit", "asked", "joined", "over_limit"}`: how many
  pauses the ball was asked about, how many are now one rally, and how many were over the limit. The log names each one. The wait for the finder grew by `BALL_WAIT`, 3600 s: 8 pauses of a 4K film, one at a time, at 450 s each (240 to 640 s were measured on a Mac; a slower machine takes the rest from the wait for the times). The finder writes its points
  before it reads the ball, and again after each pause. `finder_run` stops it two minutes before the job stops to wait, or when it breaks there, and takes the last points it wrote, with the joins that are proved by then: `"ball"` is
  `{"limit", "joined", "stopped": "<why>"}`, and `"fallbacks"` has `ball in the pauses`. A pause in which no flying ball shows its colour is a normal "no" and no way out. On the Mac nobody waits with a clock: there the ball step has two and a half hours (`POINT_BALL_LIMIT`), the two waits of the job together.
- **The times of the rallies** (30 December 2026). The finder runs with `--times --times-limit 20` (`TIMES_RALLIES`), 4 rallies at once (`TIMES_PROCS`; on the Mac `POINT_TIMES_PROCS`, at most 4); there is no switch. `"plan"` has
  `"times": {"limit", "asked", "sure", "over_limit"}`; `sure` counts the rallies with both ends sure. The wait grew by `TIMES_WAIT`, 5400 s: 20 rallies of a 4K film of 94 minutes took 57 minutes on a Mac. More rallies need more time and no more memory. A stop works as for the ball in the pauses: the times that are known by then stay, `"times"` has `"stopped"`,
  and `"fallbacks"` has `times of the rallies`. `POINT_BALL_LIMIT` is for both steps together. A read that breaks is counted in `"errors"`, and one that should learn the colour of the ball in `"no_colour"`; both are in `"fallbacks"`.
  That a film does not show the colour of the ball is a normal answer, and no way out. The step has 12 GB in the job, and 5 and one for each of these rallies on the Mac (`cost`): one pause of a 4K film at a time, up to 4.7 beside the 1.5 of the finder, in a process that gives it back, or up to four pauses of a 1080p film at once, about 1 each; and then a process and an ffmpeg for each rally that is read at once. These share the threads of the step.
- On the Mac: `COURT_FF_WRAP` is the lock for every 4K read of the court and of the finder, `POINT_THREADS` its threads, `POINT_PROCS` how many processes find bodies (1), `POINT_READ_THREADS` the threads of the one read of the finder (as `POINT_THREADS`), and `CLEAN_WIDTH=2880` keeps full 4K
  pictures out of Python (the parts of the reel are then drawn at 1.5 times 1080p, not 2). A `CLEAN_WIDTH` that is no multiple of 32 goes down to the next one: its height is then even.
- **The start that was found first** (30 December 2026). `match/film-plan.json` has `"found"`, one entry for each clip: where the finder found the rally before the ball corrected its serve (`found_s` of the point, or its
  serve when the ball was not asked). `null`: the job cannot say which point it is, and the rally has no score box.
  The ball can move a serve by more than 4 s, up to the serve of another point. So the score box takes the one row of the count within 2 s (`honest.COUNT_NEAR`) of that start and nothing else: no row there, two rows, or one that is not
  sure is no box. **A count that is made after the ball corrected the serves must keep its rows at the starts that were found first.** The serve decides only when the plan has no `"found"` at all (an older run, a plan by the sound).
  `honest.first_found` is the one reader for the job, the drawer and the kept drawings. It uses the list only when the plan is the plan of these clips (as many, at the same places in the film, each start at its own rally). If not,
  one line in the log says why, and the rallies are as with no `"found"`. `honest.count_row` is the one rule for the job and the drawer.

**Measured by unseen film.** The model of each column was taught on the other two films only. The method was chosen with all three films in view, so this is not a clean test.
The labels of the ends are the moment when the ball is dead.

| The film that the model does not know | IMG_7826, 942 to 5200 s | IMG_7788, 600 to 2100 s | IMG_7679, 1500 to 3000 s | a fourth film, 1500 to 3000 s |
|---|---|---|---|---|
| points found | 135 of 153 | 51 of 54 | 43 of 46 | 52 of 54 |
| pairs of points in one | 0 | 0 | 1 | 1 |
| finds that are no whole point (part, fault, nothing) | 29 | 12 | 6 | 4 |
| rallies of 15 s or more, whole and in the reel | 9 of 14 | 7 of 9 | 3 of 4 | 4 of 5 |
| rallies of 20 s or more, whole and in the reel | 2 of 4 | 1 of 2 | 2 of 2 | 2 of 3 |
| reel clips that hold one whole rally | 31 of 34 | 14 of 15 | 12 of 13 | 12 of 14 |
| reel clips that run more than 6 s after the end | 6 | 4 | 2 | 4 |
| end of a point: usual error, and 90% under | 0.1 s, 3.4 s | 0.6 s, 3.8 s | 0.8 s, 1.9 s | 1.0 s, 2.9 s |

The fourth film (another day, a phone 2.4 m high) was never taught: it is read by the model in this folder. Its labels were open when the rules for a high phone, for damaged sound and
for a faulted first serve were made. To teach it as well changed nothing that counts (265 for 263 of 307 points, but 18.4 for 18.6 long rallies in the reel), so it stays a test film.

The model in this folder was taught on all three. On its own films it finds 250 of 253 points, joins none, and puts 26 of the 27 rallies of 15 s or more in the reel. That flatters.
A shorter film to learn from gives a weaker model (IMG_7826 has 60% of all points): more labelled films help more than any new rule.

**The clean test** (three parts of 25 minutes that no builder saw, labels made blind, scored by somebody else: two parts of a fourth film, IMG_7705, and the late part of IMG_7679;
144 points): 139 found (the version before: 131), 2 are in a pair (10), 3 missed (all under 2 s), 29 finds that are no whole point (36). 26 of the 28 reel clips hold one whole
rally. The end is at most 2.4 to 5.9 s late for 90% of the points (before: 6.9 to 8.0 s). Of the 5 rallies of 20 s or more, 4 are whole in the reel. The fifth (28.5 s) has a
faulted first serve 9 s before its own serve: that version joined the two, called the point not whole, and kept it out of the reel. (`no_second` and `late_starts`, below, were made for this case.)

- **The end is the dead ball**, found from the players and the sound. The players stop about 2 s later. It is late when the players stay in place, or play the ball on, after the point:
  about one reel clip in five then runs 6 to 13 s after the end (26 s by the one join). Do not use it to say when a point was decided.
- **A clear serve inside a point cuts it** (`w_inside`, `inside_from` in the model file), so a long rally starts at its own serve and the short point before it stands alone. A weak
  second serve, 11 s after a rally whose players do not walk away, still gives two points in one (one pair in 253 points).
- **A rally of 15 s or more may be a little less sure** than a shorter one (`LONG_LESS`): a missing long rally is a larger fault than a clip that runs on for a few seconds.
- **A faulted first serve and its second serve are one point.** A find of 5 s or less, with the serve that counts at most 11 s after it, is a serve that did not count (`second_serves`) when
  all stand where they stood (`same_places`): three or more of the four known, nobody more than 1.2 m to the side, and in one half at least the player at the back is at the same side as
  before, and the one in front too. After a real point the server and the partner change sides and fill the same two places, so a list of places alone is not enough: it took 3 real points
  out on the labelled parts, and this rule takes out none (with and without the sound). All faults of one point lie within those 11 s: there is no chain from fault to fault.
  The point starts at the second serve, `first_serve_t` keeps the first, and the clip starts 2 s before the second. On films that the model does not know the start is right for 57 of 73
  faulted first serves; 10 more have the fault as an extra short point, in 4 the find still runs from the fault on, and 2 of the points are missed.
- **A find that starts at the fault is cut at the second serve** (`late_starts`) when play had stopped, a serve is likely 4 to 11 s after the start, and all stand where they stood. The limits are strict:
  it was right 3 times with the sound and once without it, never wrong, on the labelled parts. That is a small number. Where it does not cut, the clip starts 2 s before the FIRST serve, and
  the serve inside does not count against the clip (`no_second`).
- **A damaged place in the film does not end a rally** (`mend`). Where a picture is missing or a hole of 0.2 s or more is in the sound, two finds are one when the second comes within 6 s and no clear
  serve opens it. With one picture and half a second of sound taken out of 73 rallies, at three places each, 11 of 219 were cut in two without this rule and 4 with it.
- **A break ends at a first serve that did not count**, but only when at least 35 s have passed (`PAUSE`): a ball that somebody passes back looks like such a serve.
- **The odds of each moment are a mean over 48 copies of the boxes** (31 December 2026, `steady`, `SHAKES`, `SHAKE`). The box of a player is known to a pixel or two. A place behind the net, or a body at the tape, moves by 2 to 4 m with such a pixel:
  one picture was then enough to cut a long rally, to join two, or to move an end by seconds. So all boxes are moved a little, 48 times, and the answers of the trees are averaged. In one copy each box of each picture has the same move, about 2 pixels
  of the 1280 px picture for each edge, from a fixed table (`moves`): so each run and each machine gives the same points. A new move for each picture is wrong: a player who stands still then seems to walk, a dead pause looks like play, and two rallies became one.
  The mean may cut a rally, and it may move a start or an end a little. It proves no play (`held`): 2.5 s or more at a start or at an end, or play in a pause, that the boxes as they are do not show, is not taken. Only the ball can join two parts.
  Of the points of 9 s or longer, this share was found again (80 % of the time in common) after noise on the boxes, 10 copies each, without the ball:

  | Film | noise 0.5 px, before | now | noise 0.1 px, before | now |
  |---|---|---|---|---|
  | 1080p, 39 minutes, two runs of the detector | 0.918, 0.927 | 0.971, 0.969 | 0.980, 0.986 | 1.000, 0.998 |
  | 4K, 85 minutes | 0.934 | 0.980 | 0.981 | 0.993 |
  | 4K, 94 minutes | 0.979 | 0.986 | 0.985 | 0.985 |

  Without `held` the numbers for 0.5 px are 0.975 to 0.999, but then a start was 5 s earlier and two parts became one, and nobody had asked the ball. Moves of 1 pixel hold less. Moves of 3 and 4 pixels hold about as much, but they put the start of the match
  of the 85-minute film back into the knock-up. It costs 5 to 15 seconds a film. The tables above are from the finder before this change. They were not made again.
- **A rally can be cut in two.** By a high lob all players stand still for 3 to 8 s, as before a serve. A cut is now the main reason why a long rally is missing (6 of the 8 that
  the table loses; a late start and a join lost the other two). The late half is kept out of the reel when it follows closely with a weak serve (`SOON`, `NEW_SERVE`);
  else it can come in as a clip that begins in the middle of the rally.
  `--ball` joins such a cut, and only when the ball is seen in play in the pause (`point_finder_rules.one_rally`, `ball_joins.py`). How the players move cannot tell a lob from the talk after a point: a rule that
  went by their moves alone made one join on four films, and it was wrong. The finder asks about every pause of 3 s or more in the match whose join would make a rally of `REEL_MIN` or longer, alone or with the pauses beside it (`to_ask`),
  and only when that rally can come into the reel: when eight rallies are sure already (`REEL_OF`), it must not be shorter than the eighth of them. The found points decide that, and no clock. The ball is asked about all that the join would cover: up to the serve that counts, also when a first serve that did not count came before it.
  A lob can cut a rally into parts that are all short, so the pauses are those between the parts as they were found, before a part is taken for a first serve that did not count: that guess hid the middle of a rally.
  No sign says no by itself, because each lies a little higher or lower when a box moves by a pixel. Each adds to the `doubt` of the pause: the odds of a serve after it, each second over 8, a first part that hardly begins with a serve, and a serve in order (`serves_next`).
  A pause with a doubt of `DOUBT_MOST` or more is not asked. Then `ball_exact.py` reads the pause, 3 s before it and 3 s after it, at the full size of the film, and `in_play` holds the ball against the rules of the game: no two bounces on one
  half (or within 1.5 m across the net line), no two hits on one half (but when the second one, 1.6 s later or more, meets a ball that comes over the net, only the hit between them was not seen), no hit into the own half, no hit straight into the fence on the fly; measured (not bridged, conf >= 0.5) in at least 10 tenths of a second and never unseen for more than 2 s;
  no touch later than a ball can fly, and one more touch after the pause; no serve in the pause or after it (a bounce, then a low hit on the same half on a ball that hardly moves over the court; not when the ball came over the net to that bounce, as a deep lob does: `flew_in`); two-way play: a hit in the pause
  with a touch on the other half before it, after which the ball lands on the other half and is hit again, or comes back; and in nobody's hand in `[a - 0.5, b + 0.5]`. So one dead ball knocked back over the net joins nothing. A dead ball that both
  sides send to and fro until a serve that is not seen as one obeys every rule of play: that is what is left. A read that fails, a time without a camera and a colour that the film did not show all mean "no".
  The joined point says `joined_s`: from when to when it looked like a pause.
  On five films there are 149 pauses of 3 to 8 s. The finder of 30 December asked about 19 and joined four rallies, all four right by eye; with the rules of 30 December the same four join when they are read again, and none of 40 dead pauses. It is known to miss three: in one the far player's hit was not seen, one goes on
  with a pair that seems to serve in order, and one ends in the pause itself. A knock-up looks like play to the ball too, so the pauses before the match are not asked about, and a doubtful serve before the pause adds to the doubt.
  Without `--ball` the answer of the finder is the same as before to the last number.
  `--ball-limit N` asks about N pauses at most: the least doubt first, then the longest rally, then the earliest. The others stay two points, and the log and the answer
  (`"ball"`: `asked`, `over_limit`) name them: "not asked: over the limit". It is a number and no time, so a slow computer gives the same points as a fast one. A read that fails or is killed is a "no" with its reason.
  The answer is written before the first read of the ball (`"done": false`, nothing joined), after each pause, and after the last one.
  The cost: 4 to 10 minutes and up to 4.7 GB for each pause of a 4K film with 60 pictures a second, 2 to 3 minutes and 1 GB for 1080p with 30, on a Mac that did other work too. With the rules of 31 December 2026 the 4K films of 85 and 94
  minutes have 3 and 6 such pauses, read one at a time, and the 1080p film of 39 minutes has 11 or 12, up to four at once. Half the width and half the pictures cost a third, but the ball was then seen in 162 places and not in 317, and in another pause in 59 and not in
  358: a wrong pause was refused by a tenth of a second only, so the full size stays.
- **When a rally begins and ends** (`--times`, `rally_times.py`, 30 December 2026). The finder knows when players move and when it sounds like play. A first serve that did not count, a ball that is handed over and the talk after a point
  look the same to it, so a found rally could begin up to 11 s before its serve, or go on for seconds after the ball was dead. With `--times` the ball says both. The rules are those of the game:
  - The start is the serve that counts: hit low behind the service line, into the box across, by a player who dropped the ball, or on a ball that was not in play for `QUIET` s; and the ball must go over the net and come back after it. A fault, a let and a ball that is lobbed over do not count.
    Where the serve itself was not seen, the return is not taken for it: the ball before a return comes in faster than one that a server drops (`FAST`). A serve near the start of a read counts only when what was before it was read too, and nothing was in play there.
    The ball must also have been with the server: when it touched the other half less than 2 s before the hit, or was seen in flight away from there (`busy`), the hit is a return. That is measured in ball sizes in the picture, so it holds for any camera.
    And the ball must be seen to bounce slowly beside the one who hits it, less than a second before (`bounced`, `dropped`): when nothing was seen before a low hit into the box, it can be a return. Where only the bounce in the box was seen this is not asked.
    Of all the balls that a server drops, the last one before a ball goes over the net is the serve.
  - The end is the second bounce on one half, a bounce on the half of the player who hit it (that is also a ball into the net, and one that comes from the other half and moves back to the net when it falls: `turned`), the fence on the fly, a ball in a hand within `QUIET` s of a bounce (then the end is `IN_HAND` s after that bounce at most), or a bounce after which nobody hits it for `SILENT` s.
    A hand after a hit, or much later, proves nothing: a player can carry a second ball. A bounce at a place that is not known to a metre, of a ball that did not come over the net, is no bounce but the place where a lob left the picture. One that came over the net must be known to 2 m, and each to a metre across the court.
  - Where a touch can have been missed, the end is not sure: a ball that may have come off the net onto the half of the hitter, the glass of the other half on the fly, a hand between a bounce and the hit after it, and a hit right after the fence. All that matters only when it is more than a second before the end,
    and when the ball does not go over the net and come back after it.
  - Where two reads share some seconds, one touch that both saw counts once, as the read saw it that is surer of it (`better`): near the edge of a read the place of a touch is known badly. A touch that one read has twice (nearer than `SAME`) counts once too (`beside`).
  - Two touches that are further apart than `LONGEST` (a lob, and one touch that was not seen: 4.2 s) are no seen play between them. Where the ball itself was not seen there either, or for more than `HOLE` s, nobody knows whether a new point began.
    No end after such a gap is sure. No ball flies for longer than `FLIGHT` s (3.2) either: after such a time a touch was missed, and the rally can have ended there. A dead ball is sent back, and sometimes once more, so only `AGAIN` (3) shots over the net after it prove that it was still play (`breaks`).
    A find that holds two rallies, or a returned fault and the serve that counts, has no sure start and no sure end.
  - What these rules do not prove is not sure: the time that was found stays, and `times.start` or `times.end` says why. A time that would reach into the point beside it is not taken, nor an end before its start.
  A sure start is within half a second of the serve; when only the bounce was seen, the hit is reckoned back from it. A sure end is within 0.3 s for a bounce or the fence, and within a second for "in a hand" and "nobody hits it after its bounce".
  A changed point has `found_s` and `found_sure_s` (what was found) and `times` (`start`, `end`, `start_sure`, `end_sure`, `whole`, `seen_s`). `whole`: the ball was followed from the serve to the end. The middle is read too, because two sure ends can be of two rallies. `seen_s` is the whole length when `whole`. Else, when the serve is sure, it is the one stretch of play that begins with that serve: nothing after the ball was dead, after a hole or of a later rally. When the serve is not sure, it is the longest stretch in which the ball was seen in play.
  The reel then goes by `proved`: the seconds that are proved to be play, times the sureness that it is one rally (1 when its start is sure). A rally with a sure start and at least `REEL_MIN` of proved play is in the list also when the odds of one whole rally are low. A rally that was not seen whole can stand before a shorter one that was: the stretch that was seen of it is longer.
  Where less than the least length of the reel (`REEL_MIN`) is proved, `proved` is 0: such a rally does not jump before those that nobody asked about, and stays among them by its old score. One that was seen whole and is shorter is out.
  `--times-limit N` asks about N rallies at most, in the order of the score of the reel, also those that are in it only when the ball shows that they are one whole rally. One that can never be in it (too short, cut by the film, or of the warm-up) is not asked. `over_limit` has the others.
  The colour of the ball is learned in the middle of each rally that is asked, and a rally that does not show it for `LOOK_SEEN` s takes the nearest: with a colour from a minute away the ball of a whole rally was not seen.
  An end must agree with what the players do: a ball that is dead more than `TOO_LATE` s after the found end, or that nobody was seen to hit more than `SOONER` s before it, is not sure. A rally is read in parts that share `SEAM` s, and a touch in both counts once.
  The film is read at 1920 px and about 30 pictures a second at most (`Ball.window`), so a 4K film with 60 pictures a second costs about the same as 1080p with 30: 9 to 12 s of one core for a second of film, 20 to 55 s of film for a rally, and 1 GB for each process.
  That is not enough to prove a join in a pause, which is why `--ball` still reads everything. Without `--times` nothing changes, to the last number.
- **The match begins where the serves come in order** (`warm_up`, 26 December 2026). Before that day the warm-up ended at a break before which the odds are low. On IMG_7826 that rule took three
  games of the match away. Now two things count for each rally: who serves (`serve_end` and `serve_side` of a point, read from the places of the four players by `score_readers.form`), and how much its odds lack.
  In a match one pair serves, from the right and the left in turn, and then the other pair. In a knock-up there is no such order. `match_starts` weighs both for each possible start.
  The rule has two users with different costs, so it gives two answers:
  - `match_from_s`, for the reel. In doubt less is cut. A rally where nobody is seen to serve, or a weak rally, proves nothing by itself: the serves that are seen must be out of order (`DISORDER`). So a knock-up
    in which no serve is seen stays in, and a match that starts slowly keeps its games.
  - `start_sure`, for the game score. In doubt it is false, and `start_why` says why: `short_film`, `no_warm_up_seen` (the film may begin in the match), `may_begin_earlier` (the last three rallies before the
    start could be a game, or the first rally is not a serve from the right, or the first turn of serve is shorter than a game), `may_begin_later` (a start in a later game is nearly as good, or the first games can be
    practice), `no_points`. Without a sure start no game number is sure.
  - **Practice cannot be told from the match** (`may_be_practice`). Friends serve a few times each, or play a game or two, and then begin at 0-0. In the pictures practice that is played in order looks as game 1 does. So
    the start is sure only when nothing can have begun again: the first game is whole, and through the first four turns of serve (`TRIES`) nobody stopped for 25 s or more (`STAYED`) and the sides are seen to turn (`ORDER`).
    A pause where the fifth turn begins counts too. A turn that one wrong end cuts in two is one turn, and when no two sides of a turn are read, the start is not sure.
    The players change ends after games 1 and 3, and that nearly always takes longer than 25 s. **So on a real film the start is hardly ever sure: on none of the four films.** Another sign than the order of the serves is needed for it.

  On IMG_7826 the match begins at 421.0 s (before: 943 s), on `zetn` at 372.0 s (1123.5 s), on IMG_7788 at 675.0 s (0: its warm-up stayed in), and IMG_7679 has no warm-up (as before). None of the four starts is
  sure: IMG_7826 rests for 84 s after its third game and IMG_7788 for 77 s after its first, as a film does in which the match begins there. A person who labelled IMG_7788 wrote "first serve after the warm-up" at 675.5 s. On `zetn` the serve at 356 s may be the first one: then one rally is lost.
  1,000 planted films (the knock-up of one of three films before any part of another match, one rally in twenty left out): 93 lost a rally, none more than 3; 448 kept a part of the knock-up, 2.4 rallies in the
  mean over all. 1,000 matches without a warm-up, from any point: none lost a rally. No start of these 2,000 films was called sure.
  **No sound:** the odds of the rallies are weaker, so less is cut. Without its sound IMG_7826 still begins at 421.0 s, and `zetn` and IMG_7788 keep their warm-up (0.0 s).
  **A short film:** the start is looked for in the first 20 minutes, and in the first half of a film under 40 minutes. With fewer than 10 points after that nothing is cut, and `start_why` is `short_film`.
  The rule was made on these four films, so count again on a new one. Where its numbers come from:

  | Number | Value | Source |
  | --- | --- | --- |
  | `SAME_GAME` | 0.8 | rule of padel: a game has 4 points or more, and most have 5 to 7 |
  | `TURNS`, `FROM_RIGHT` | 0.85 | rule of padel (the sides in turn, a game begins at the right), less a guess for rallies that are missed or false |
  | `RIGHT_END`, `RIGHT_SIDE` | 0.99, 0.97 | counted on four films: 295 of 295 ends, 269 of 271 sides |
  | `UNSEEN[0]` | 0.06 | counted on four films: matches where no serve is seen at a rally |
  | `UNSEEN[1]`, `BLIND` | 0.5; 0.03, 0.8, 0.3 | chosen on the same four films (a player who is hard to see for a while) |
  | `NO_SERVE` | 0.5 | guess |
  | `LACK`, `PULL`, `MOST` | -3.7, 0.6, 1.0 | chosen on the same four films |
  | `DOUBT`, `NEARLY` | 4.0, 0.5 | chosen on the same four films |
  | `DISORDER` | 1.0 | guess: a little more than twice what a start at the right side gives alone (0.44). The three knock-ups give 2.1 to 3.6, and ten weak rallies of a match with no serve or half of the serves seen give 0.4 at most |
  | `GAME` | 3 | rule of padel: a game has four points, less one that is not found |
  | `FIRST`, `LATE` | 1200 s, 10 points | guess |
  | `STAYED` | 25 s | rule of padel (20 s between two points), and 5 s for the error of the found end |
  | `TRIES` | 4 | guess: before a match each of the four players tries his serve once at most |
  | `ORDER` | 0.75 | guess: halfway between any side (0.5) and the sides in turn (1.0) |
- **It finds play, not the ball.** It makes no call on a line, so order 12 (4K for a ball call) does not touch it.
- **A phone that slid** (`no_camera_s` in the court file, or after `usable_s`): the points there are read with the nearest camera and say `camera: "nearest"`. In a test on the three films, 22 stretches of
  120 s lost no point, also with the phone turned by 3 degrees. This is for places to about a metre. Never take a line call from it.
  A picture that does not show the court again (the phone fell) is a true gap, and a match that stands alone between two such pictures counts as chance.
- **A film without a sound works, but finds less**: 135 of 153, 47 of 54, 45 of 46 and 53 of 54 points by unseen film, and 39 clips in place of 76 (a clip must be surer).

**A strange film** (`guard` in the model file) gets no reel list, and `strange_film` says why: the bodies do not fit the camera of the court file, the tape of the net is at a wrong height,
the pictures show too few players, or the points are not like a match.

*Is the camera right?* Players stand in the same way on every court, so a wrong camera shows in nine measures (`stance`, all in `signs`): the height of the near bodies, of the far ones, of the far ones at the
net against the near ones, of all far ones against the near ones, and at the left against the right; how far from the net the front player stands, in each half; where the middle of the pair is, in each half.
`fit` holds the usual value and the limit of each. `misfit` is all of them together (1 is the limit of one; `fit_all` the limit of the sum). With fewer than 250 pictures of a pair in play the limits are wider.
The usual values are the mean of five right films. Five films is few: a film with other habits (children, beginners who stay at the back) can be refused.

- The five right films have a misfit of 0.5 to 0.9 (the same when a film is judged by the values of the other four); the limit is 1.3. Of 20 quarters of those films, 19 pass.
- Of 243 wrong cameras (59 for each of five films) that lose more than 5% of the points, 235 are refused (the guard before this: 143). Among them: a tilt of 0.8 degrees or more, a height that is 0.25 m wrong, a
  focal length that is 10% wrong, a turn of 3 degrees to the side, a camera that lies 5 degrees on its side, one that is 1 m off to the side, and pairs of errors that cancel in the height of the bodies.
- **What it cannot see for sure**: a tilt of half a degree, a height that is 0.15 m wrong, a focal length that is 5% wrong, a camera that lies 3 degrees on its side, a camera 1 m off along the court, and a tilt of 1.5 degrees with a focal length 12% off that hides it. On some films these lie as close to the usual values as a right
  camera does (misfit 0.7 to 1.3), and they lose 5 to 12% of the points. So do not read "not strange" as "the camera is right to a hand".
- `null` means not measured (fewer than 50 bodies, or 50 pictures of a pair). A film with no height, no depth or no side measured gets no reel, because then nobody can say that the camera is right.
- Virtual phones (`point_finder_views.py`) at the near glass, 1.5 to 3 m high, all pass. From the far glass 3 of 15 do not: no real film from there was at hand.

*The tape* is measured only where a low phone sees it hide the far feet, with 200 boxes or more. One thing that stands still (a chair, a banner behind the glass) can look like the tape:
from a phone at 2.4 m it gave 1.22 m and 1.29 m, and stopped two good films. So what stays in one place is left out (`ONE`), one thing after the other, so that a large one does not hide a smaller one.
With 114 boxes the line of a right film was 0.83 m, 0.03 m from the limit, and one pixel is 0.02 m there: that was luck, so 100 boxes are no longer enough. From about 2.2 m up there is no tape to measure, and that is no fault.
It also sees 40% of the bodies missing, not 25%.
**It does not always see a film that is only a knock-up.** In odds, a lively knock-up looks like a slow match. Such a film can still give a reel.

**Damaged sound.** Two of five films had 8 and 11 damaged packets in the sound track, about half a second each. ffmpeg drops them and says so only on its error channel, so the sound after
each one came half a second early: 5 s at the end of the film, and the tool then refused it. `sound_of` now keeps the time (`aresample=async=1:first_pts=0`), and a hole is no click. `sound_holes_s`
in the output says how many seconds are missing between the first and the last sound of the film (from 0.1 s on). A sound that starts late or ends early is another thing: `sound_from_to_s` gives
the film seconds it covers, and points without it say `sound: "none"` and need the sureness of a film without a sound. The time without sound is unknown to the finder, not quiet: a file filled up with silence gives the same points as one that is not. A track that is silent from end to end counts as no sound, and `sound` says so. `modal/fastreel.py`, `fast_points.py` and `run_all.sh` read the sound without this. A check that seeks in the film does not show the fault.

**Why the numbers are so few** (`MEAS`). The first version also used how many bodies the picture shows, their sizes, the ball, and any depth. On the second film the usual serve odds
fell from 2.5 to -0.15 and points ran together. The main cause was the far depth: the box of a far player often ends at the tape of the net, and the floor behind that line is
25 m away for a phone at 1.5 m and 14 m for one at 3 m. Do not add a number that says what the view shows. Test each new number with `point_finder_views.py`, which shows the
labelled film to other phones. It cannot copy the ball, another match, another sound, or the faults of the detector.

## The window of the tall reel (`tallfollow.plan_play`, 25 December 2026)

The tall reel shows a window of the wide picture. The rule of the owner: the picture follows the play smoothly, and
keeps the player who hits in view. The older planner (`tallfollow.window`) follows the ball and knows only the hits that
the sound gives. On two real films it lost the near player who hits in 20% and in 27% of the near hits.

What the planner does now, when `TALL_FOLLOW=1`:

1. **It writes down what the files say about the play** (`known_play`; the check of the finished reel reads the same facts):
   - the near hits (`near_hits`): the start, the end and each hard turn of a ball flight next to a near player, and each hit in
     the sound for which one near wrist is clearly the fastest. A wrist alone, less than 1.2 s after a surer hit and with no ball
     on the far side between them, is no hit: it is a hand that shades the eyes, or a partner who gets ready. Nor is a wrist under
     1.5 times the limit of a swing (`SWING_CLEAR`) when a far wrist is faster and swings (`FAR_TAKES`): a near player who only runs moves the wrist a little too. Nor is a near wrist without a clear lead (`SWING_LEAD`)
     over that of a far player who swings, when the ball was seen last beside that far player (`FAR_REACH`) less than 1.1 s before (`CROSS_S`): the ball is still over there. When two flights have a place for that last moment, both are beside that player, or the wrist decides;
     Nor is a wrist alone less than 1.2 s after a surer hit, and under 1.5 times the limit of a swing, when the ball was seen over there only on its way out: the first far hit that a flight shows after the last surer hit comes with the sound or less than
     0.6 s after it (`CROSS_LEAST_S`), it is the start of a flight that comes back at once (a turn can be a bounce), and the ball was seen last more than 280 columns (`SWING_BALL`) from that player. The sound is of that far player (`theirs`): no near hit is
     worked out there, and the check asks for that one. A far hit soon after the sound alone is not enough: a smash is on the far side after 0.3 s;
   - the end of a flight from the far court is often no hit: the ball bounces on the floor beside a player, or goes past, and is not seen any more. While it still comes down there it is a hit only on the body or
     within a racket's reach of it (`END_REACH`: 0.3 body heights), or when that player is heard to swing at that time (`END_HEARD_S`). Beside the body it is no hit when the next sound that is no far hit comes before the ball is seen at the far side again;
   - what is no ball: a "flight" that lies on a body and goes along with it (`split_riders`: slower than 2.1 body heights a
     second against that player) is a logo, a collar or a racket. It proves no hit and no place of the ball. The speed is the whole way from point
     to point (a volley comes and goes back), and only a player whose box has points of the flight in it is asked, not one who runs elsewhere. A "flight" that hardly moves for 1/3 s or more is a thing that lies or hangs there (`STILL_SPEED`: the box
     round all of its points grows by less than 0.62 heights of a far player for each second; the steps are not added up, because a place that shakes by one pixel makes many of them).
     A flight up at the far end with no near player over it is measured against the far players: ten metres away a ball makes a small way. It says where the ball is, and proves no near hit;
   - a ball of the next court (`_not_ours`, by the rule of `_next_court`: high in the picture, flat and far to one side) gives no place, no hit and no way. It stays ours round the serve, when a sure way of our ball is the same ball,
     and when a flight of our ball ended where it begins or begins where it ends: that flight was cut in two;
   - **the way of the ball where nobody sees it** (`ball_road`). The ball is seen in 14 to 43% of a point, and least near the
     camera and at the sides. But a flight that leaves the far side and comes down past the far players' feet must be played by a
     near player, and its points say where. The columns go by in perspective: slowly at the far side, fast near the camera. A flight
     that is seen for less than 1/3 s (`ROAD_SEEN_S`) makes no hit and takes no heard hit away, unless it was seen deep in the near court already (`ROAD_DEEP`). A ball that comes at the height of the net never gets past those feet in the picture. It counts too
     when its way sideways gets twice as fast and ends above 4 heights of a far player a second (`_grows`). When such a ball still goes up, only a
     sound can say when it is played: without one it makes no hit. The sound of a clear far swing says nothing about that (`_far_swings`), and a sound while the ball is
     well inside the picture with nobody beside it is its bounce. The worked-out way starts at the speed that was seen last (`GOES_ON_S`: 0.2 s), then goes on to the hit. This part takes for granted that the camera is on the back glass, with the far players at the top of the picture;
   - the hit of a player who is outside the wide picture (`ball_road`, `unseen_hits`, `beside_film`). **No window can show that player, but the window has a place then**: it goes with the ball, stands at that side of the film, and stays there
     until the ball is seen again inside the film and going away from that side, or a hit is proved elsewhere (`_stay`). Time alone does not release it. When the ball is seen just before that hit it has its room on that side, at the price of a hit: an arm and a racket often reach into the film there. A hit at a place in the film where nobody is tracked is something else: the window is there. The ball says where such a hit was only up to
     0.07 s after it (`HIT_BALL_S`): twice as long after it, the return is in the middle of the court already. This is asked before the ways back to the far side are drawn: such a way is only a
     line from the last known hit to the next sighting, so it is no reason against a hit between the two. When both near players are in the picture nobody is outside: a ball that
     goes out at a side then belongs to the one who is closest to it (`_near_here`), but not a ball that was seen past the box of that player already: that is a winner, and the window goes to its side (`past`).
     A hit is outside only when the player was seen last at the very side of the picture (`_last_seen`), and when no ball is seen in the picture at that hit (`_ball_at`). A ball that is seen there says where the hit was. A player whose track ends inside the picture is still
     in it, and the hit is where they were;
   - the hits of the far players (`far_hits`), for the window only: the start or a hard turn of a flight beside one, or a heard hit with a far swing;
   - **the ball near the camera** (`strong_flights`). There the ball gets faster and bounces, and the linker of the ball file cuts or drops its track, while the detector saw it with its best score.
     The planner joins those sightings (`cand` in the ball file) again, for itself and its check only: sure ones, each where the step before it points, for 0.12 s or more, or right after the bounce of
     another such way. **A long smooth way needs no sure sighting** (`LONG_LOW`): a high ball before a roof or before trees is seen weakly in each picture, but for 0.36 s and more on one line. That gave 85 more ways in 24 rallies of three films; by eye it was the ball in 84,
     and one could not be decided. Where a sure way has the ball elsewhere at that time, the sure one stays.
     A sure way in a clip also gives the other flights of that clip their places back; a long way alone does not (`firm`): a slow spot and the ball of the next court came in with it.
     A long way that has no sure sighting at all must pass the test of the next court too (`_next_door`: high, flat and at a side; or as flat as that, with the middle of its places in the outer quarter of the picture: a light in the glass). It never takes a flight of our ball away, and never keeps a flight of the next court.
     **A shorter way of that kind** (`SHORT_POINTS`: 8 sightings, over 0.3 of the picture) only says where the ball is at a time when nothing else does (`glimpses`): it makes no hit and touches no flight. A way on a near player is a hand or a racket and is not used. Nor is a way with a step faster than 10 body heights a second (`SURE_MOST`; the fastest real ball on 29 clips: 8.4): spots that flicker. The detector, the linker and the ball file are as they were. A ball file without `cand` gives the plan without this part.
2. **It writes down what must be in the picture at each frame**, each thing with a weight. The order: the hitter and the
   ball at a near hit (0.3 s before to 0.3 s after); the near player to whom the ball flies, from then until it is on its way back (`hold` of the hit, `W_HOLD`; when both do not fit that player gives up at most a quarter of the box for the ball);
   the server up to 0.5 s after the serve, with room round them only up to the
   serve; a near player who ran to a side of the picture and is still seen there, but not in the last 1.5 s before a hit of another player; a
   player at a weak sign; the ball, at the same price where it is seen and where its way is worked out; the near player who hits next;
   and, at the lowest price, **both near players, whole, whenever both fit in 1200 columns** (`W_BOTH`). Without it a partner stood
   half cut at the edge of the window, or was left out, for 38% of the time in which there was room for both (50 clips); now for 13%.
   This wish holds only while the ball fits in with the two, or while nobody knows where it is: **the ball goes before the partner who waits**.
   The server is the player with the fastest wrist, but not a near player when the first ball round the serve comes from the far side (`_far_side_serves`). When the job knows which team serves, that goes first.
   A near hit with the ball at the racket round the serve says who served (`_served_near`): the ball is often seen first a good way after the serve, near somebody else.
   But the time of the serve can be late, and then that hit is the return. So a far server keeps the serve when the far wrist swings clearly, when the near one is not clearly faster, or when the ball was seen beside the far server before that hit (`_keeps_serve`).
   So too when a flight that comes near begins in front of the far server before that hit (`SERVE_FRONT`): the ball of an underhand serve is often seen first when it is on its way. When no ball of the serve is seen at all, the near hit takes the serve.
   **When the play is wider than the window**, the window first opens to 1200 columns (larger bands above and below), and when that
   is not enough the ball and its hitter go before the partner who waits: that partner can be outside for 1 to 3 s.
   **While the window waits for a server who is not in the picture and comes in later** (as often with a camera that stands low), a near player who is in it is
   whole in the window (`W_HERE`), and the empty side gets the room that is left.
   At every other time the only near player in the picture is whole in the window too, when the ball and its room fit in with them (`W_LONE`). Before, the room beside the ball was dearer than that player, who then stood half cut at the edge for up to 2 s.
   These wishes for a near player of whom nobody knows that they hit next can be let go: when the window cannot bring that player into view it does not move toward them, and when a ball that is seen would be lost for them, the ball goes first.
   **The window does not travel without a sign that the check can read too** (`_blind`). When no ball is seen or worked out, no hit is near and no near player clearly swings, nobody knows where the play is. The window holds its place then (`C_STILL`), and keeps
   (`W_KEEP`) **both near players when they fit in 1200 columns** (when they stood too far apart since the last sign, only with 80 columns to spare, `KEEP_ROOM`: else the window goes to and fro with each step of theirs); else the one to whom the ball flew last; else the only one who is in the picture; else, after it stood at a side of the film, the one who is closest to that side. A far player who hits in that time goes before the two, when the three do not fit: the window has the middle of that player for 0.1 s before and after the hit (`W_FAR_ONLY`), as the check asks. A run to a side or a weak sign
   do not move it. It leaves only for the next sign, when it would come too late for it.
   **A way that is asked for much later waits** (`too_early`, 2 January 2027). With no sign a column costs the same at each frame, so the plan joined a way for the two players 2 s later to one that it made already, and crossed the court while nobody knew where the play was (165 columns over what was asked for, where the check lets 160 pass).
   Now the plan is measured when it is made: where an edge goes 80 columns (`EARLY_WAY`) further than anybody asks for in the next 1.2 s, a column costs twice as much from the frame where it gets ahead (`EARLY_DEARER`; not before: that way is asked for) and the plan is made again, three times at most, each time twice as dear. The new plan is kept when its longest early way is shorter and the ball is lost in no frame more; else the old plan and its prices stay. This comes before the search for a calm width, because a slow machine can have no time for both: here a plan may have a change of the width more, and that search plans with the prices of the plan that is kept. It does not run again after the width search: in 400 made-up clips in which that search ran it made no new early way. A plan that is not too early stays as it was, to the last decimal (15 of 16 clips of two runs of one film).
   **At the side of a hit beyond the film the window stands for 2.0 s at most without a new sign** (`STAY_MOST_S`), at a price that no other player outbids (`W_STAY`). Then it goes back to the near players with 300 columns a second (`BACK_SPEED`), or faster when it would not have one of them after 1.2 s (`BACK_S`), and never over 420: the check gives it 1.8 s without a player in play. When the ball came back in that time, or was hit elsewhere, the way back is a way like the others.
   **The end of the point is a sign, not a wall** (`_live_until`). The point goes on after the job's end, by the same rules in the plan and in the check, while the next sign comes less than 1.5 s (`DEAD_S`) after the one before it, and for 3.0 s at most (`LIVE_MOST_S`). A sign is a ball in a flight that gets somewhere
   (`LIVE_SPEED`: 5 body heights of a far player a second from its first to its last place; balls in play had 5.8 to 8.7, balls that roll or bounce out 3.9 at most), or a sound with a real swing of a player. Only the plan of the tall window and its check read this value: not the length of the clip, the score, the replay or the sound.
   For the 1.5 s after the last sign the ball can still come back: the window holds its place (`known` 0) as at any time without a sign. After that the ball is dead (`KNOWN_DEAD`) and the window stays with the near players. A run to a side does not hold the window while the ball is seen elsewhere.
3. **It plans the place and the width together, for the whole clip at once** (`_solve_play`: a linear programme, solved
   once, or twice when a near player can fill a view that would be empty, and again for a calm width). The whole clip is known, so the window leaves
   before the hit, with no lead time to tune. The width goes from 920 to 1200 columns only where 920 cannot hold what
   matters. With a `TALL_VIEW` below 700 the width stays what it is.
   **The width changes seldom**: about once in 10 s (`SIZE_EACH_S`), the measure that the owner accepted. A plan with more changes that a viewer sees (`width_changes`) is made again with a price on each
   column of change: the smallest one that is enough, found by halves. A plan that has few of them is not made again, so it stays as it was. When the time is over the last good plan stays.
   The price has a cap (`C_SIZE`, 5.6): a quiet stretch of more than about 7.5 s still gets the narrower window and the larger picture. A price up to 32 kept two whole clips at 1200 columns. A clip can so have more than one change in 10 s when its play asks for it.
4. **The limits are hard, in the plan and in the follow file.** Each edge of the window moves at most 420 columns a
   second, and its speed changes by at most 1200 columns a second per second. The width changes by at most 110 columns a
   second, and that speed by at most 220 a second per second. `plan_faults` checks each finished plan against them, with
   0.1% of room for the numbers of the solver, and a plan that breaks one is not used. The follow file keeps six decimals,
   so the stored numbers keep the limits too, at 24 to 120 frames a second.
5. **The time is limited.** The plan has about 30 places a second whatever the rate of the film is, and the frames between
   them lie on the mean of the lines between the places. It never has more than 3000 places: a long clip gets fewer a
   second. Below 9 a second there is no plan; at 30 frames a second that is a clip of more than 5 minutes. A clip of this
   reel takes 0.3 to 1 s (up to 3 s when the width is made calm), and a clip of 210 s took 1 to 3 s on a Mac. The whole plan gets 8 s (`PLAN_SECONDS`).

In far play the window has a far player in it at their hit (`W_FAR`, as dear as the ball), and nothing else of the far side. It stands
still when the far end is in it already (a window of 920 columns in the middle holds the whole far baseline).

Measured on the 15 stored clips of two films, before and after. "Hitter out" means that the middle of the
player's box is outside the window at the hit.

| | film 1 before | film 1 now | film 2 before | film 2 now |
|---|---|---|---|---|
| hitter out, every sign of a near hit in the ball file | 39 of 146 (27%) | 18 of 146 (12%) | 28 of 141 (20%) | 4 of 141 (3%) |
| ... only the flights that are not on a body | 6 of 59 (10%) | 2 of 59 (3%) | 3 of 73 (4%) | 0 of 73 |
| ... only the hits seen by eye on the pictures | 7 of 32 | 2 of 32 | 5 of 40 | 0 of 40 |
| ball out at a near hit (first row's signs) | 40 | 19 | 26 | 5 |
| no near player in the window, one in the wide picture | 23.5% of the rally | 7.3% | 21.9% | 3.5% |
| ball in the window, where it is seen | 86.6% | 89.3% | 88.3% | 96.8% |
| largest speed, columns a second | 465 | 420 | 447 | 420 |
| largest change of speed, columns a second per second | 2156 | 1200 | 2156 | 1200 |
| turns in 10 s | 2.4 | 1.6 | 1.8 | 1.6 |

The 18 and the 4 that remain in the first row were looked at one by one: none is a hit (a logo on shorts, a wrist, an
elbow, the edge of a racket). In the 2 of 32 the hitter stands outside the wide film itself.

**Which planner ran.** `TALL_PLAN=ball` keeps the older planner (`window`). `local_finish.py` sets it, because its check
before the drawing (`reel_qa.preflight_reel`) plans with the older one. The older
planner also runs when there is no new plan: no `scipy`, the 8 s are over, a clip that is too long (above) or too short
(less than 8 places of the plan: fewer than 8 frames at 30 a second, than 26 at 120), less than 9 frames a second, a rate or a
width that is no number, or anything else that goes wrong. `plan_play` never raises: it gives a checked plan, or None with the
reason. The log says which planner made the window and why, and the follow file has the same in `planner` (`play` or
`ball`) and `planner_why`. For the new planner the follow file also has the width of each frame in `views`, and
`reel_qa.py` reads it.

**The older planner does not keep the limits above.** It has soft limits only: on the two films below its window reached
465 columns a second, and its speed changed by up to 2156 columns a second per second (2025 on a small test clip). A reel
that fell back to it can move harder than this section says. Look at `planner` in the follow file.

**The size of the film.** All limits are for a picture 1920 columns wide. `render.py` gives `plan_play` the width of the
picture that it really draws (`width`), and the answer and the limits are in the columns of that picture. `TALL_VIEW` can
be 606 to 1920: a narrower window would need more lines than the picture has, a wider one more columns. `render.py`
refuses other widths with an error before it draws a frame.

**The ball after the serve (25 December 2026).** The owner saw two moments where the window lost the ball for 2 s, and the check had
passed both. The cause was the same: the ball went to a player outside the wide picture, so nobody was tracked there, and at the
same time a pattern on the shirt or the racket of the partner looked like a flight. That was a "proven hit" of the wrong player,
and the window waited there. Measured before and after, on the 15 clips of two films, and on 7 clips of film 1 that were cut by the
video chip and in software (their tracks differ a little):

| | film 1 before | now | film 2 before | now | film 1, chip, before | now | film 1, software, before | now |
|---|---|---|---|---|---|---|---|---|
| ball in the window, where it is seen | 99.7% | 100% | 95.4% | 99.5% | 97.2% | 99.6% | 97.7% | 99.5% |
| ... where its way is worked out | 86.5% | 98.3% | 96.6% | 99.5% | 91.0% | 98.5% | 92.4% | 98.9% |
| hits with the middle of the hitter in the window from 0.3 s before to 0.3 s after | 85 of 90 | 89 of 90 | 73 of 80 | 80 of 80 | 70 of 80 | 79 of 80 | 70 of 80 | 79 of 80 |
| clips that fail the check below | 5 of 8 | 0 | 4 of 7 | 0 | 5 of 7 | 0 | 4 of 7 | 0 |
| mean speed, columns a second | 101 | 102 | 109 | 98 | 105 | 110 | 113 | 110 |
| turns in 10 s | 1.35 | 1.30 | 1.61 | 1.18 | 1.62 | 1.47 | 1.87 | 1.62 |
| clips with 3 turns or more in 3 s | 1 | 1 | 0 | 1 | 0 | 0 | 2 | 0 |
| mean width of the window | 1042 | 1073 | 1059 | 1079 | 1068 | 1092 | 1076 | 1103 |

The largest speed (420) and change of speed (1200) are the same: they are hard limits. The price of a turn (`C_TURN`) went from 40 to 120, because
the window that follows the ball more closely also swung more for the last few columns; at 120 it turns less than before and is 2% wider. "Seen" and "worked out" use the new facts for
both plans. When all boxes, wrists and ball points are moved a little at random (1.5 columns, 5% of a wrist speed) and 3% of the flights are left out, 7 of 87 plans fail the check
(3 of 87 with all flights); with the plans of the older code 18 of 29 did.

**The ball that still left the picture (later on 25 December 2026).** The owner looked at two new reels: the turns are fine, but sometimes the ball goes off the screen. Eight such stretches were
looked at picture by picture. For nearly all of that time the files knew where the ball was. The causes: the linker had dropped the ball near the camera, though the detector was sure (five of the eight); a flight
at the far end was taken for a pattern; the ball of the return hid a hit at the edge, from the planner and from the check; the wish to show both near players won from a ball that was known. `strong_flights`,
`HIT_BALL_S`, and the higher prices `W_BALL` and `W_ROAD` are the answer. Before and after, on 50 clips of two films, both judged by the facts of now:

| | before | now |
|---|---|---|
| a ball that is seen is outside the window | 8.9 s | 0.8 s |
| a ball whose place is worked out is outside the window | 14.2 s | 2.3 s |
| ... together, of the 683 s in which its place is known | 3.4% | 0.5% |
| failures of the check below | 26 | 0 |
| hitter in the window at the hit | 556 of 581 | 576 of 581 |
| turns in 10 s, mean of the 7 sets of clips | 1.53 | 1.53 |
| the same small shakes as above, 29 clips 6 times: plans that fail | 94 of 174 | 4 of 174 |
| ... with 3% of the flights left out | 98 of 174 | 6 of 174 |

A second review (26 December 2026) found two moments where the window turned to an empty court: the joined sightings had taken a flight on to its floor bounce, the bounce counted as a hit, and the real hit
one second later, heard and with a clear swing, was dropped. The check had the same facts and passed. Now such an end is no hit, and the check believes the players before a place that is only worked out. On the 50 clips
this took away 39 hits that were none (some moments are in more than one set of clips); in 22 of these places the swing that is heard 0.3 to 1.3 s later is a hit now.

What the window still cannot do:

- A lob that leaves the wide film at the top, or a ball beside it, is in no window.
- A ball that is seen only shortly before it reaches a side goes there faster than the window may (420 columns a second): it is outside for a few pictures.
- With the ball first, a near player who waits is cut or left out more often than before (85 s now, 69 s before, of the 660 s in which there was room for both).
- `strong_flights` was measured on 29 of the 50 clips: the ball files of the other 21 have no `cand` any more.
- A player outside the wide film stays outside, and so does their hit. The window stands at that side of the film until the ball is back, or for 2.0 s; a near player who is in the film can be outside the window for that time.
- From a hit at one side to a hit at the other side the window needs about 2 s. A ball needs about 1.1 s to come back, so for up to
  0.3 s on the clips above the ball can be outside.
- When the two near players stand at the two sides, 1200 columns hold them only at the edges, or hold only one.
- The time of a worked-out hit without a sound is a guess of 1.1 s after the far hit; it was up to 0.6 s wrong.
- A near hit with no ball in the file, no sound and no swing is not known.
- A wrist speed near the limit of a swing (0.045) can still go to either side of it.
- **To measure again on a third film**, because two films leave little room: `ROAD_SEEN_S` (1/3 s; a ball that comes back from the side glass was seen for
  0.30 s, the shortest real way for 0.37 s; 0.45 s breaks 8 of 36 plans) and `RIDE_SPEED` (2.1; patterns go up to 2.00, balls start at 2.21).
- Known, not fixed, numbers of the picture: `SWING_BALL`, `TURN_SPEED`, the 80 above a box and the 300 at each side are columns of 1920. `plan_play` turns each picture to 1920 first, so only a direct
  `known_play` at another width is wrong. And a film of 25 pictures a second gets a plan that is up to 130 columns elsewhere, from times that are rounded to whole pictures.
- Known, not fixed, seen on made-up clips only: a slow ball beside a player who walks, or in front of a player whom the side of the picture cuts, counts as a pattern, and a logo that shakes counts as a ball;
  a hitter outside the picture is missed when the ball is seen for 0.3 s only; a soft near block is lost to a far wrist that is a little faster; and a ball that comes back from the side glass can give its hit to the player it passed.

**The check of a finished tall reel** (`reel_qa.check_play_framing`) asks what the planner aims for, with the same facts
(`tallfollow.known_play`) from the ball and track files. It adds no measurement of its own: what the files do not show, it cannot see.

Why it passed the two moments above: it believed the same false hits, so "the hitter" was in the window; a heard hit without a known
hitter was skipped and not counted; where the ball was not seen it was not asked, and any near player who hit next was enough; and the play could
be outside for 1.8 s. Now:

1. At each near hit, also a worked-out one, at least 75% of what the planner wants of the hitter (the visible box) is in the window (only what is in the film counts. Of a body that the side of the film cuts, a third of the strip that is seen is enough, `PLAY_STRIP`, when the window stands so near to that side that it loses no more than a quarter of a whole body),
   and from 0.3 s before the hit to 0.3 s after it the middle of the hitter is (one picture may miss). At a place in the film where nobody is tracked
   half of 160 columns there is enough. A hit by a player outside the film is written down as "outside the film" (`hits.outside_film`): no window can show that player, but the window must be at that side, at most 160 columns from it, or it fails. A later sound with no ball and no clear swing, before the ball is
   seen back, is that hit: the first time was a guess from the flight, and the window is judged at the sound. But a ball that is seen in the film at that hit decides first, and the window must have its place. The time of a worked-out hit that is not heard is about right only: there one moment within
   0.6 s is enough. Each hit where something is cut is in the report, with the share.
   From the moment when the ball flies to that player until it is on its way back (`hold`) their middle is outside for 0.5 s at most. When the hitter before stood at the other far corner, a window that is as far as a legal one can be is right (`in_time`, 100 columns).
2. Each other heard hit is judged by the near player who swings, before anything else, when it can only be that one (`asks`): 75% of them is in the window, wherever the ball is. When a near and a far player both swing at 0.7 of the fastest wrist or more, or the ball is seen somewhere else, nothing says who it was (`maybe`):
   a hit where such a near player is not in the window is **not judged**, and neither the ball nor somebody else who is in the window passes it. The same when less than half of the near player with the fastest wrist is in the window and nothing says that the far side made the sound, and when a far wrist under 1.5 times the limit of a swing is all that says so while a near player outside swings too. Then comes the ball, where its place is known; else the players who clearly swing. Where the ball's place is only worked out, the players come first: a near one who clearly swings. When
   one left the picture at its side, no ball is seen in the film at that moment and nobody else can have hit it, the hit is outside the film (`heard.outside_film`). The track of that player must have ended at that side at most 1.5 s before (`SIDE_FRESH_S`), or the ball flew over that side or came back from there (`side_turns`); else nobody knows where they are, and the hit is not judged (`lost`). A sound in the 2.0 s after a hit beyond the side, with no ball seen, is that hit.
   Only right after a near hit that is heard too, a swing is a hand that shades the eyes. With neither it is not judged, and it is counted (`heard.not_judged`, with the times).
3. Where the place of the ball is known, seen or worked out, it may be outside for 0.5 s, and only within 0.5 s of a hit the hitter in
   the window is enough. The plans that lost the ball had 0.57 to 2.2 s, the plans of now 0.3 s at most.
   Where it is not known, a player in play must be in the window: the near player who hits next (from 2 s before) or who hit in the
   last second; at other times each near player; after a hit outside the film the side where it was, until the ball is back, for 2.0 s at most; more than 1.8 s without one fails. A last ball that flies over the side, with no sound and no hit after it, was out: nobody played it, and for those 2.0 s the window need not have a player. Only a ball that truly leaves: seen last at most 280 columns from that side, fast enough to get over it, and in the window then. This is the weak part of the check. A far player
   never counts: the far end is in nearly every window.
   **`judged` says for which share of the point the ball or a hit is known** (46 to 83% on the clips above). Below 35% the clip is not judged.
   `blind` gives the longest stretch where neither is known (1.1 to 5.6 s): the play line of the job names it, for a person to look at.
   **While no sign says where the play is, an edge of the window may move 160 columns** (`PLAY_BLIND_WAY`), each edge by itself, and what it needs to stop from the speed that it had at the last sign. More fails ("the window moved blind from .. to .. s"). A far hit is no sign, here and in the planner. More is right only for a goal, as far as that needs and not much earlier:
   a near player whom the window had and who walks, the near players that the planner keeps, a far player who hits in that time, and one of the next signs. A way back counts whole, from the place where it turned. While the ball is over the top of the picture (a lob: it left over the reach of a far player) the window may set out early.
   A window that stands still is no fault: the seconds are counted (`no_sign`).
   **The check must have seen enough** (`PLAY_LEAST_BY_HITTER`): of the hits that can be a near player's, 50% of a reel must be judged by the player who hit, or the reel fails. Under 35% in one rally the share of that rally is "not judged": the play line of the job names it with the numbers (`hitter_not_judged`), it fails nothing and it stops nothing,
   also not with `--strict`. No hit counts twice: a sound that is a hit already known is not one more. A reel in which no near player who hits is in the window at any hit (`hitter.shown`) fails whatever the share says, and a rally with nothing to count is not judged. Sounds of the far side (`afar`) and sounds after the ball is dead do not count, and a rally with fewer than 3 such hits is not asked: an ace is a good rally.
4. The plan of the window is whole and can be watched. It fails when it ends before the point ends, or more than 0.25 s before
   the clip ends; when the window lies outside the picture; when it is as wide as the film; when it jumps (an edge goes faster
   than 3000 columns a second from one picture to the next); and when it swings (an edge goes more than 1500 columns in one
   second). A jump is a cut, and right, when no other jump is within 1 s and it is within 0.5 s of a proven hit or keeps at
   least half of the window. The planner makes no cuts, and stays at 420 columns a second.
5. A `tall.mp4` that is not higher than wide fails.

Not judged, with the reason, is a clip without a ball file, without tracks, without the time of the serve, without a near player
in the tracks, without one known near hit, with less than 35% of the point judged, with a number in the follow file that cannot be right, or with a list of widths
that is not as long as the list of places. That is no pass: `ok` is false and `--strict` ends with 1. `checks.play` in
`qa-report.json` has the verdict of this check alone and its counts, and `reel_qa.py` prints them in the line `TALL_PLAY`. It
is made last, and it is a pass only when each clip and `tall.mp4` could be judged; another check that fails or stops does not
change it. `near_signs` there is the first row of the table above ("every sign of a near hit"); it is a number, because most
of its misses are no hit. How near the ball is to the middle (`containment`, `mean_center_offset_px`) is also only a number,
to compare reels with.

Known limit: a check of the wide reel only (`--layouts wide`) still reads the follow files of an earlier tall reel in
`match/reel-tall/follow/` for its older checks (coverage, server, ways of the window). Take that folder away first when the clips have changed.

The other checks of `reel_qa.py` (the share of frames with a ball, the ways of the window, the server) are as before, and
the 15 clips do not pass all of them. `local_finish.py` still draws with the older planner, and its check before the drawing
judges that window by the same rules: it now stops a reel in which the older planner loses a hitter.

## What is not done

- A whole film's stretches come from the sound alone, as the phone's do. A break where two players hit balls can be
  chosen (the lesson above); `fast_points.py` drops a clip that shows its near pair too little, and no step checks for
  four players and a serve yet. No step reads the winner of a point, so a whole film's reel never has a score today.

- The Modal job has no 3D ball step, so its reel shows no speed of a hit. The step for the exact court is built and tested on the Mac, not run on Modal and not deployed. What is missing after that is a ball read at 4K, the
  step `ball_3d.py` after it, and a measured error of the speed. With the exact court of one film, the fastest hit was 73 km/h of one player on the 1080p ball
  and 86 km/h of another player on the 4K ball.
- The fast reel names the far players clip by clip, where its voices agree (`who.py`): on the clips of 25 November
  in 7 of 8 clips, all right by eye. A clip with two women or two men at the far end in like colours keeps no far
  names: the man/woman voice is silent there, and the look alone is too weak (on these clips it never passed 0.08).
- The rally of a fast-reel clip comes from the sound alone (`fast_points.py`): on 24 November two titles of eight
  were wrong ("27-second rally" for a rally of 12 s, "18-second rally" for 15 s), because the phone hears half of the
  hits and a clip can hold two points.
- The shot counter is an estimate. With `SHOTS` it leaves out the sounds that are proven not to be shots
  of this ball; a bounce can still count. No rally has a count that a person made to compare with. A video
  at 60 frames a second is the next test.
- The score is not proven for a whole match. `score_log.py` checks a log of every point against the rules
  and the final score, and `scorebox.py` draws the result. The only log so far agrees with the typed score in
  two sets of four (see the lessons). No detector writes the log yet: a model that reads frames did, at a
  cost that is too high for every match.
- The picture is not 4K and the slow motion is not true 60 frames a second. An upscale of a whole frame is
  28 seconds here, and a frame in between is a guess: a racket at full speed stays a blur.
- No music, and no "funny moments" part: the laugh measure found nothing strong in this match.

## What this already cost to learn

- **An mp4 encode adds pictures at the joins of the parts.** ffmpeg's default for an mp4 is a constant rate: where
  the sound of a part is longer than its picture, the next part starts a little later, and ffmpeg copies a picture
  to fill the gap. A join of four test parts had 369 pictures and its plain encode 370. A picture number of the
  join is a picture number of the encode only with `-fps_mode passthrough` (`share.key_args`).
- **Name people from the whole match, never from one clip.** In one clip two or three players are in
  view. Five versions of the lab page failed on that.
- **Two people in one frame are never one person, and partners share an end.** These two rules do more
  than any model.
- **The clothes of the camera end do not hold at the far end.** There the players are small, seen from the
  front, in the shade behind net and glass. A black shirt with a white print read lighter than a plain
  slate one, and every colour rule swapped the two partners with full confidence. `farmodel.py` splits the
  far pair without labels (the upper body only, so the split is not "left and right"), then answers one
  question for each pair with two independent voices. Both must agree.
- **A sound is not always a shot.** One "shot" was a high five, two were a ball picked up, and a
  "55-shot rally" was serve practice between two sets. `plan.py` and `build.py` have a rule for each.
- **A tracklet lives on detections, not on the pose.** A pose model follows whoever is biggest in the box:
  one tracklet moved from a far player to the near player who walked in front.
- **No name is better than a wrong name.** A tag shows only where the whole clip is sure.
- **The upscale model damages faces.** It made eyes into dark smears. A portrait is real pixels from the
  largest sharp face of the match, and a replay keeps every head out of the upscaled picture.
- **Stereo and wrist speed do not tell which court a shot comes from.** The players of this court already
  fill the full range of level and time difference between the two channels. The wrists of the near players
  move as fast between two sounds (median 1.36) as at a sound (median 1.31).
- **A far player behind a near player gets no tag.** The tag sat on the back of the near player and read as
  a second name for that player.
- **Read the times of the frames from the packets.** `-skip_frame nokey` with `-show_entries frame` printed
  73,612 lines for 5,258 pictures. `run_all.sh` counts the two and stops when they differ.
- **Ask what the video is before reading a pixel.** The phone recorded HDR (10 bits, HLG, wide colours).
  Read as normal video it is grey and flat, and two reels went out like that. The owner asked "is some
  colour adjustment needed?" before anybody ran `ffprobe`. `hdr.py` converts; `build.py` asks each time.
- **A rally of a minute does not fit in memory as frames.** The first ball finder held every frame and the
  kernel killed it at 11 GB. It holds nine frames now, with the same result.
- **The ball is clear when it is slow and invisible after a hard hit**, at 30 frames a second. So a shot is
  not "two flights meet": it is a flight that ends or starts at a player with an arm that moves. A racket
  that swings is also yellow enough to count as "the ball at the racket": that helps, but it is not proof.
- **Weak clues do not decide a whole rally.** Two labellers let one pass over all the sounds decide every
  label (the turn of the pairs, the time between shots). They cut rallies of 31 and 33 sounds to five and
  three shots, and joined the sounds after one point to its rally. The summary of all six rallies showed it;
  the one rally that was looked at in detail had looked right. The labeller now says only what is sure, and
  the end of a rally comes from one strong clue: the ball stops flying.
- **A replay needs the whole player in the picture.** One showed an arm at the edge and a name tag.
- **A name tag stays whole inside the picture.** A player at the edge had a tag cut to its last three letters.
  The tag now moves in from the edge, and a player outside the vertical crop gets none.
- **A tag stands over a head that is surely there, or it is not there** (`name_tags.py`, 29 December 2026). The
  reel means to show, in the first 5 s of each clip, a tag over each player with a sure name, near or far. The tracker also gives a
  head to a player whose legs alone are in the picture, with weak points: a tag hung over empty court, then
  jumped up when the player walked in. The place of every tag is now decided before the first picture is drawn: a clear head
  inside the picture, no other person's face, title, corner or tag under it, and one second or more in one piece. Two
  tags side by side move apart, and each pointer stays over its own head; before, one of them moved up and stood over somebody
  else. A far player has no name where the camera of the exact court is not known (`track.py`), so has no tag there.
  In a replay the name stands once: the line at the bottom has it, and the tag shows only when that line says something else.
  When the track goes over to another body, the tag ends there. The plan and the drawing take the window, the title and every other
  graphic from the same functions of `render.py`: when the plan had its own copy, it missed the title and the counter.
  `test_name_tags.py` has a made-up track for each rule, and it draws short parts with `render.py` and looks where each tag stands.
- **`head -1` on a script that prints more is an error in the log.** The first line was read and the rest
  raised "Broken pipe". The result was correct, but a watcher that looked for "Traceback" stopped early.
  `rally_shots.sh` reads the first line with `sed -n 1p`.
- **Equal ends is not equal winners.** The reel gave each pair three points at the camera end, and every
  point in it was won by the same pair. A player of the other pair said so at once. The pipeline does not
  know who won a point, and six still frames of a rally's end do not show it to a careful reader. Until
  that is solved, `cand_points.py` lists the best points with a sheet of each end, and a person says who won.
  The person's answer for 18 points: 9 for one pair, 6 for the other, 3 "cannot tell". All six points of the
  reel were among the 9. `plan.py` with `WINNERS` now shares the points between the winners.
- **The rules of padel do not repair a weak detector. Measure before you promise.** I told the owner that
  the rules could teach the machine who won each point. `score_decode.py simulate2` then showed it: with
  the game limits, the rules and the typed final score, a detector that is right for 80% of the points gives
  a correct score on screen 62% of the time, 90% gives 81%, 95% gives 90%, and 98% gives 96%. So the score
  needs a detector that sees the end of almost every point, and matches with known winners to measure it.
- **A heard score is a strong hint.** `score_decode.py simulate3`: with a detector that is right for 80% of
  the points, the score on screen is right 60% of the time; with a score call heard before 40% of the points
  (right four times in five) it is 79%, and before 70% of the points it is 87%. So a microphone on the
  players' side of the glass is worth more than a better guess of each point.
- **A serve is where a point starts, and the camera end shows it.** `serve.py` reads the formation before
  the first sound of a point from one picture a second: 140 points, 124 of them served from the camera end.
  The far end needs poses at the full frame rate. Loudness does not tell the two ends apart: the phone evens
  out the level.
- **A recogniser with a hint invents what the hint says.** With a hint of score words, the strong recogniser
  wrote "Four three. Four four" over the noise of the warm-up. `hear_calls2.py` counts a call only when the
  pass without a hint agrees. `hear_voice.py` looks for speech in the whole match first: it found the set-up
  at the phone and "Game is over" at the end, and nothing from the court. A phone behind the back glass does
  not record the score calls in a usable way.
- **Check that an instruction fits the place before you give it.** The owner was told "1x lens, it is
  sharper". From the back wall the 1x lens sees the full width of the court only from 7 metres; the 0.5x
  lens from 3.6 metres. The far half of the court is 70 pixels high from 1.3 metres; from 3 metres about 2.2
  times that, from 4 metres about 2.8 times (calculated, not yet filmed).
- **A person labels fast when the page asks one thing.** `label_page.py` makes one file with a clip for each
  point and two buttons, and gives the answers as one line of text. It needs no account and no network.
- **Fast forward is not a highlight.** The long rally at six times the speed was "not fun to watch". It is
  off (`FAST=1` turns it on); the rally shows its last seconds at the true speed.
- **A phone on the back glass does not hear a score call.** In the ten seconds before each of 98 points the
  recogniser returned nothing or its own filler ("Thank you for watching"). Speech needs a microphone near
  the players.
- **A stronger recogniser does not hear what the microphone did not record.** `scribe.py` sent the twelve
  seconds before each of 98 points to a paid recogniser. It returned text for five of them, and none was a
  score. Two free recognisers and one paid one agree: the sound is the limit, not the recogniser.
- **Let a recogniser judge a voice when no person can listen.** It wrote "Jarek" and "Tikalai" for the team
  names, and "Barzoo" for "versus" with the deepest voice behind the effects. That voice was dropped.
- **Two microphones on one fence hear the court behind the fence as well as their own.** A sound from the next
  court arrives with the same time difference and the same level as a sound from the mirror place on this
  court. The time difference says which half, not which court. A third microphone that is not on the same
  line (the phone), the video, or the voices of the four players must tell the courts apart.
- **A voice detector in front of the recogniser drops far voices.** With it, a match of 94 minutes had speech
  at the start and at the end only. With a low threshold it kept 8 words in ten minutes; the recogniser
  without it wrote 400. The detector expects a voice near the microphone.
- **Two runs of one recogniser on the same sound write different sentences.** Even loudness against raw sound,
  ten minutes: 91 of 261 words agree. Where nobody speaks it writes filler ("Thank you.", "We'll be right
  back."). So a word of a far voice counts only when two runs agree, and free text is not a fact. A paid
  service returned no text at all for the same ten minutes.
- **A recorder that writes 32-bit numbers does not distort a hit.** The loudest hits were above the normal
  maximum and kept their shape. Two recorders of one kit stayed together to a hundredth of a second in 90
  minutes. A person who says the side aloud at the start ("this is the left side") names the file for good.
- **A paid recogniser wants short pieces and a raised level.** One file of ten minutes of far voices came
  back as one tag, "[background noise]", and was charged in full. The same sound in pieces of 20 seconds,
  30 dB up behind a limiter (`scribe_chunks.py`), came back as sentences. A person checked ten clips: three
  had a right text from any method, and this method was right on all three.
- **Players do not call the score for a microphone on the fence.** Two recorders, 94 minutes, 563 pieces of
  20 seconds: 177 had text, ten looked like a score call, and a second recogniser (`tx_recheck.py`)
  confirmed two, each in one of its two runs only. One "five-all" was "my ball". So speech is a check for
  the score, never its source. The score must come from who won each point.
- **A recorder keeps test recordings beside the match.** A tool that joined every file started each clip 4
  to 6 seconds early, and its result was reported before the fault was seen. FFmpeg's `concat` of files
  with two sample formats read noise and gave no error. So: take the files over 20 seconds, decode each on
  its own, and run each new joining tool on a pair with a known answer first.
- **Line up the phone and the fence by loudness, not by single hits.** A hit reaches the phone and a
  recorder on the fence up to 50 ms apart, and the difference changes with the place of the hit. Rises in
  steps of 5 ms gave a peak 6 times the spread, at a wrong place. The loudness curve with 50 values a second
  and the slow level removed (`tx_phone.py`) gave a peak 105 times the spread, the same in each ten minutes.
- **The phone records the sound field, and only Apple can open it.** An iPhone 16 or newer writes a second
  sound track of four channels (tag `apac`). FFmpeg cannot decode it, and its plain copy drops the settings
  block that the decoder needs. `apac_cut.py` copies the track by hand into a file of 3 MB a minute, with no
  picture and no location tags; the copied bytes equal the source. A Mac with macOS 15 decodes that file
  with `afconvert`: a cut of 90 seconds came back as four channels, and 21 of 39 hits arrived from one narrow
  direction. The error in degrees is not measured yet: the piece had six hits with a known hitter. Choose a
  test piece where the truth exists before a person is asked to do a step.
- **A rented machine behind a proxy needs two things that no error names well.** The Modal client says
  "Could not connect" until `modal[api-proxy-support]` is installed. A function with a graphics card says
  "add a payment method", also inside the free credit. `modal/ingest.py` brought 7.4 GB from a shared link
  to a volume in 3 minutes; `modal/gpu_check.py` decoded 120 seconds of video in 6 on an L4 card.
- **Three microphones find more points than one.** The phone alone, at four hits or more, gave 117 rallies in
  96 minutes, with gaps of two minutes. At two hits or more (the third argument of `audio.js`), and with both recorders on the
  fence on the same clock, the list has 248 candidates: 71 from all three, 71 from two, 106 from one. Frames
  of the ones from a single source show play on the court and also an empty court. So the labelling page
  has a "Not a point" answer, and no guess removes a candidate before a person sees it.
- **A page for hundreds of points links its clips.** Eighteen clips fit inside one file; 248 do not. With
  `LINKED=1` the page points at `clips/001.mp4` and so on (`label_clips.py`), and it keeps the answers in the
  browser so a person can stop and go on. Make the picture small before the colour change: the other order
  took 2.5 times the processor time.
- **The court lines belong to the camera place, not to the code.** A second match was filmed with the wide
  lens from higher up: the net's foot moved from y 570 to y 455 and the side walls became twice as steep.
  `court.py` now reads `match/court.json`; draw the lines and the zones on two frames before the long steps.
  And they belong to the film, not even to the place: the phone is put there by hand every match. `court_find.py`
  finds them per film (27 November 2026). Its first try fitted a camera to the three white lines alone: cameras
  from 0.1 m to 3.7 m high fitted them to 2 px. The three lines leave the focal length and the tilt open, and only
  the side walls close them. A good fit to some lines is no proof; the lines that were not fitted are.
- **Answers that live in a browser are lost by a new version of the page.** A person answered 33 clips; the
  page showed its copy line only after the last clip, so a new version with a copy button was published,
  and the answers were gone. Give the copy button in the first version, and do not publish over a page
  that a person is using. Answers that matter belong in a store on the server.
- **Ask a person for a check, not for the work.** 248 clips with no estimate beside them is the work of the
  machine handed to a person. Estimate first, then ask about the unsure ones and a small random sample.
  And cut each clip to the end of the point: where the sound sources disagreed about the last hit (75 of
  142 candidates, by more than 2 seconds), the middle value showed a serve and no result.
- **Sounds of the next courts join points into one "rally".** In a hall with play on both sides, the last
  point of a match came out as "the marathon, 57 shots": 60 sounds in 88 seconds, of which the camera saw
  11, and the ball stopped four times in between. The point had 10 shots. `build.py` now splits such a
  case at the last long stop of the ball; the numbers card had shown 57 as the longest rally.
- **Two recorders on the fence do not say which half a hit came from, yet.** The arrival-time difference
  against 54 shots that the camera was sure of: far shots +32 ms in the middle and 87% on the right side
  of zero, near shots -5 ms and 56%. 65% right in all. The far recorder hears a near hit badly, and the
  next court fills the gap. A try to place each sound with the phone as third microphone gave noise.
  The camera says the hitter's end; the sound does not.
- **A portrait with a fence behind it is cut out as a fence.** The chooser took the largest sharp face; the
  person-cutter then kept the fence post and a wrist. The sheet of all cut-outs showed it in a minute, and
  portraits on plain grass came out whole. The choice was made by hand for that reel; a rule is not written.
- **A long step can outlive its job.** One job may run two hours. The shot count of a rally of 95 seconds
  took 40 minutes, and the reel would have been stopped in the middle. Give each long step its own job.
- **The score is automatic, and a player is never asked who won a point** (the owner, 19 November 2026). A
  page that asks about points is a tool for the people who build the detector. It asks for context, not for
  a bare label (`context_page.py`): how the point ended, who hit the last shot, and why a clip is not a point.
- **In a busy hall a third of the "rallies" are not points.** Of 19 random rallies of four hits or more that
  a person checked, 7 were not a point: one in the warm-up and six inside the match, one of them with 14
  sounds. The candidate list from sound needs the picture before it is a list of points.
- **A warm-up has a shape.** Over 3 minutes the share of time inside rallies goes above a half, then falls
  under a quarter when the game starts; two matches gave the same drop at 9 minutes, and the second one had
  "ready?" in the speech and the first serve formation on the frames a minute later. The first reel of
  that match opened with a warm-up rally of 26 shots called "Point of the match". Where the players stand
  at the first hit, and the hits a minute, did not separate warm-up from game.
- **An arm that moves is not a shot.** A "smash replay" showed a player who lifted his hand while he talked:
  the wrist was fast, and a ball of the next court gave the sound. Two "sure" shots at one end under 0.9
  seconds apart cannot both be shots. The counter now goes by the turn of the teams between the shots the
  camera is sure of (`by_turn` in `build.py`); its numbers were not checked against a count by a person.
- **A lost ball is not a dead ball.** The rule "the ball stopped, so the rally ended" cut a rally 3 seconds
  early where the tracker lost the ball at the far end. Two sure shots after the stop, at most 2 seconds
  apart, now keep the rally alive; one alone can be an arm that picks up a ball. Both rules rest on one
  match and wait for a ball tracker that sees the far end.
- **One recorder can hang beside a machine.** Its floor was 13 dB above the other one's, so "the louder one
  leads" gave it the lead 93% of the time. By level over each recorder's own floor it leads 31%
  (`tx_mix.py`). Three full recordings of a match do not fit in memory together: the mix goes minute by minute.
- **Say which team is A in the answer itself.** Two pages for one match were built from two match files with
  the teams in the other order. A test in the browser showed the wrong team on a filled-in answer before a
  person saw it. The answer line of `context_page.py` carries `"A"` and `"B"` with the team names.
- **A better cut-out model, and a smaller one.** On the same four portraits `birefnet-general-lite` left no
  fence behind a player; the first model and a second one did. The full-size model of that family ended
  the process for lack of memory (15 GB); the lite one takes 7 seconds a portrait on the processor.
- **Words that only one recogniser heard are shown as "roughly".** A player's line after a point came from
  one recogniser only; the second one wrote other words. It went on the screen as a bubble because a person
  asked for it and can hear the sound; it is not a fact.
- **A replay waits where its player will be found.** The tracker found a player 37 frames into the 80 frames
  of his replay. Until then the window sat at the middle of the picture, so the replay opened on two seconds
  of empty grass. The window now holds the player's first known place from the start. The store of slow
  replays did not know the track either: its key now carries the late start, or the old pictures come back.
- **The noise of the hall comes out before the mix, and the quiet recorder leads when nothing happens.** The
  owner heard an air conditioner in the reel. Two causes, both measured. One recorder hung beside a machine
  (floor 13 dB over the other), and with equal shares at rest, half of its noise was always in the mix: the
  lead now goes by the level over each recorder's own floor, and at rest the recorder with less noise leads
  (its share went from 31% to 8%). And `tx_mix.py` now takes the steady noise down by 18 dB, for each
  recorder with its own noise picture. The noise floor inside the six points of the reel fell by 10 to
  16 dB; the loud parts (hits, voices) stayed within 0.3 dB. Removal alone, without the lead, gave 4 to 6 dB.
- **A team with no name gets one from its players** (`teams.py`, the owner's rule): the first letter of one
  player and the name of the other.
- **The copy of the video is for finding, the camera file is for the picture.** The owner said the reel
  looked like 720p. It was 1080p from a 1080p copy of a 4K file, and a replay zoom took a third of that.
  `modal/cut.py` now cuts the chosen points out of the camera file without a new encode, and `render.py`
  renders from those pieces (`HIRES`) at `SCALE=2`. Measured on the same frames: a near player 2.2 times
  sharper, the far players 2.75 times. The pieces have 60 pictures a second, so a replay at half speed
  shows real pictures. Time on four processors: 6 s for a second of a clip, 10 s for a second of a replay.
- **A highlight is a point the players react to, not a long rally** (the owner, on the reel of the second
  match). Two of six clips ended with an error and no reaction: "not a highlight". The moments of a shout, a
  laugh or a cheer in the transcripts of the recorders found the points the owner liked, and three more.
  `reel_points.py` builds from such points: from the serve, to before the next serve.
- **After the point: the reaction first, then the replay.** A reel of a professional editor, measured: no cut
  and no zoom inside a rally; after each point a close look at a player (1.2 to 3.2 s), then a replay (3 to
  14 s); cheers from the winning shot, 3.5 to 5 s, 17 to 24 dB over the rally.
- **A bubble shows only words a viewer can hear.** The owner could not hear the words of one bubble; they
  came from one recogniser. A second line of the same player was audible and stays.
- **No shot counter until a person has counted the same rallies.** It was wrong in three reels (12 for 8,
  19 and 26 "at random"). `COUNTER=0`, and `reel_points.py` always sets it.
- **A cheer waits for the players** (`cheers.py`): it starts when no voice is heard for 1.5 s after the last
  shot, and goes down by 12 dB if a voice comes back. One file for one point. A made cheer can hold words: a
  recogniser heard a sentence in one of eight, and that one is not used.
- **A clock on the wall is a second timeline.** Players remembered three line calls by the time on the hall
  clock. The clock is readable in the 4K picture (not in the 1080p copy), so clock time = video time + a
  constant, and the transcripts of those minutes held the calls.
- **A long job writes its result before it can fail.** A recogniser ran 15 minutes over the full sound and
  ended on the last piece, past the end of the file, with nothing saved. It stops at the end now.
- **A sampled frame is half a second later than its listed time.** `kf_times.txt` lists whole seconds; the
  picture of frame N is the one 0.47 s after that (found by matching a frame against the working video:
  41 dB at +0.47 s, 28 dB beside it). It did not matter at one frame a second. It mattered when the opening
  needed the same moment from the camera file: the nearest key frame was up to a second away, and two
  approved portraits came out as a player who looks at the floor.
- **The opening in 4K** (`versus.py`: `SCALE`, and `KF4K` for a folder of camera frames with the names of the
  chosen frames). The cut-out model held 12 GB with the memory arena of its runtime and the kernel ended two
  runs; without the arena the peak is 6.7 GB and the masks are the same.
- **A number on the screen is a measured number** (`"meter"` in `reel_points.py`, the box where the counter
  was). The first one is a heart rate from a player's watch: one mean value a minute, put on the clock of the
  video through the clock on the wall, and read off the line between two minutes. One value a minute is what
  the box shows; it is not a beat-by-beat reading, and the card at the end says "highest minute".
- **A line call is a part of the reel** (`review.py`): the shot, then the last 0.2 s at one eighth of the
  speed and closer, then the landing picture held with a verdict a person wrote. Nothing is drawn over the
  ball or the line.
- **The winner line belongs to the moment the ball is dead, not to the last hit.** The fifth reel said "wins the
  point" while a rally went on for five more seconds, and once before a player had tried his return. The cause
  was two things together: the time came from the last hit that a reader of frames had found, and the renderer
  moved the line forward so that it fitted before the end of the clip. `reel_points.py` now takes `dead_t` (the
  ball in the net, out, the second bounce), shows the line 0.35 s after it, and makes the clip run 2.6 s past it.
  One winner was wrong too: a smash that hit the far glass before a bounce is out, and it was read as a winner.
- **A close look at the far end is a blur.** The camera has about 300 pixels for a player at the far end. A
  window is never narrower than half the picture (`ZMAX`), and a reaction or a replay is taken at the near end
  where there is one. A point whose only reaction is at the far end shows it in the wide picture.
- **A replay starts when the tracker has its player.** A player who walked into the picture late gave a replay
  two seconds of empty grass: the window waited where the player would be found. Now the replay starts there, and
  with less than 1.2 s left there is no replay. A measured number over a head (`"notes"`) obeys the same rule:
  without the player in the track it is not drawn.
- **A slow part shows real pictures only** (30 December 2026). At half speed a film of 60 pictures a second has a real picture for each one that the reel shows (`film_clips.real_slow`, less 1% for the
  clock of a phone): it keeps its replays and slow reactions. A film of about 30 (`film_clips.near_30`) has every second one, and its replay shows **each real picture twice**: 15 different ones a second, all held for the
  same time, so it steps, but evenly. The window of the picture stands still with them. `SLOW_UNDER_60` in `film_clips.py` is the one place that says so: `'twice'`, or `None` for no slow part at all, with the reason in
  words. Until this day the pictures between two real ones were made from the motion. They are gone for good: a small fast ball became two balls or none, the racket tore, and no measure of the whole picture sees that.
  A film of about 30 has no slow reactions. Every other rate has no slow part: of a film of 50 or 58 a second some pictures would stand twice and others once, a jerk, and one of 24 or 25 has no picture for each one of the reel.
  A file states two rates, its clock and its average: a film of 30 in a container of 60 has 30 (`film_clips.real_rate`, `"real"` in `stretches.json`), and the doubles of the file are left out before each picture is shown
  twice. An average less than 1.5% under the clock is a phone that lost some pictures, and keeps the clock. The plan (`no_slow_parts`) and the drawing (`render.py` `source`) both take that one number
  (`film_clips.real_of`), so `"real"` or `"twice"` in `reel.json` (`replays`, `pictures`) is what was drawn, and `reel_qa.check_replay_merit` knows no third word. `no_replay` says why a point has none. A film of 120 is
  read at 60 for a replay, so that it plays at half speed and not at a quarter.
- **A replay on the ball names nobody** (30 December 2026). When nobody can prove who hit the last ball, or the replay with the name cannot be made (the window, the pose), the rally gets a slow look at
  its end that follows the ball (`last_shot.ball_replay`, `fast_points.replay_or_ball`), without a name and without a card. A rally with a replay with a name has none on the ball.
     - It must show a shot: the ball turns at a player whose hand swings at it, and that movement is within 0.08 s of the turn (`CONTACT`). The floor and the glass beside a player who stands turn the ball too, and so
       does a ball that a player lets go before they walk on.
     - The place where `balllink.py` cut a path in two is no shot, whoever swings there: the two halves of a lob that only flew seem to turn too. The replay with a name does not read such halves at all.
     - **Where the pose shows no hand there is no shot**, whatever is heard and however fast the ball leaves. The floor and the glass click too. And in a picture a wall does give a ball speed: a ball that falls on the back
       glass goes up in the picture with its way, and down with its way back. Of 400,000 made-up balls on that glass (gravity, 20 to 45% less speed after it, a camera 1.8 to 6 m high behind the court) 39% left it faster than they
       came and with more than two heights of a player a second; at 8 heights a second some still do, and only one real far shot in eight. So no limit of the speed tells them apart. No rally of the one film that was measured is lost by it.
     - It ends at the dead ball, with 0.35 s after it, when the ball is seen up to there (`"ends": "dead ball"` in `reel.json`), and where the ball is seen last when it is not (`"ball lost"`). A clip that ends before that
       has none. The shot is at most 2.7 s before the dead ball, and at least 0.3 s of film comes after it (`BALL_AFTER`).
     - It is 1.5 to 2.7 s of film, and the ball is seen in 60% of it or more. The end is fixed and the start moves: 0.55 s or more before each shot that it shows, or 0.3 s after one that it does not. The cuts on the beat move
       the start too, inside the room that is left (`start_room`), and not the end (`look_plan.lay`).
     - When the clip is trimmed later, all of this is measured again (`score_bridge.refine_fastreel_points`), and a replay that no longer holds goes, with the reason. `reel_qa.check_replay_merit` checks the shot, the share and the end.
- **A large ball has its own colour** (29 December 2026). The grade gives the yellow of a ball more colour, so that a small one can be seen. A ball near the lens is large and smeared, and with it two viewers took it for
  paint. Now the extra colour goes down with the size of the ball in the picture (`calm` in `reel_colour.py`: all of it up to 2% of the height of the whole picture, none from 5% on; a zoom does not make a ball larger). Only the ball changes, and only in the pictures where it
  is large: the film is read again there without the extra colour. A ball is what is yellow and was not there 1/15 s before nor after; a yellow shirt is no ball. What stays yellow then is the film itself.
- **A replay shows the last shot of the point, whole, or there is none** (29 December 2026). The plan took the fastest wrist of any hit of the rally,
  so a defence in the middle of a rally was shown as the shot of the point, with the racket behind the edge of the picture. Now `last_shot.py` looks from
  the dead ball back: each later sound and turn of the ball must have another cause, one near player alone can have hit it (nobody else has a hand at the ball or a box within `PARTNER` 0.55 of the height from it), and until the ball
  has landed at the far end twice it is never out of sight for so long that a far player can have hit it. A bounce comes down and goes up: floor and then back glass is one, and the tape of the net or the side glass is none.
  **A ball that leaves the picture at the top is not dead**: it comes back, and a far player can still smash it. A turn beside a near player can also be the floor: the ball
  must go away over the net, and a turn below the middle of the body needs a hand that swings at it. All limits are seconds or shares of a player's height, for
  each camera and each rate of pictures. Then `closeup.fit_shot` finds the closest window that holds the head, both hands and the racket
  from the swing until the ball has left, and cuts nobody's head; `render.py` moves its window by the same rule. The replay ends when the ball has landed.
  Without all of that there is no replay, and `no_replay` in `reel.json` says why for each clip.
- **A close look is drawn only when its player is in it** (`closeup.py`, 27 November 2026). A reel from the whole
  film had two close looks with no player. In one, the player walked out of the picture at the bottom left after the
  point; the tracker lost her, and the window held her last box at the edge for 2 s of empty court. In the other, the
  "hit" of a replay came in a break, and its player stood behind the side glass, small beside the glass wall. The
  track was right both times: its boxes agree with the picture, and the times agree with the film. Nothing checked
  the window against the track before the part was drawn. Now `closeup.framed` moves the window as `render.py` does
  and measures it in the tall layout (the middle 3/4 of the window's width, the narrower layout), so both layouts
  keep the same parts. The rule:
  - the player's box is in the shown window (75% of its area or more) in **70%** of the part's frames or more; a
    frame where the tracker does not hold the player counts as outside;
  - the box's median height is **0.33** of the window's height or more.

  `fast_points.py` applies it when it chooses: a reaction that fails starts later, 0.2 s at a time, up to 3 s after
  the dead ball and never shorter than 1.2 s; then the other near player is tried; then the point has no reaction. A
  replay candidate that fails is not a candidate, so the turns of the two pairs choose from good ones only.
  `reel_points.py` applies it again before it adds a part, for a plan written by hand. On that reel the eight good
  close looks scored 78% to 100% of the frames and 0.35 to 0.68 of the height; the two bad ones scored 8% of the
  frames and 0.30 of the height.
- **A line-call review first shows the whole serve land** (`review.py`, `"after"`): the full picture runs 0.7 s
  past the landing, and only then comes the slow close part. The first version cut away before the bounce.
- **The score is added last, from a log that the rules have checked** (`score_log.py`, `scorebox.py`). A log has
  every point with its server, its side and its winner. The rules check it: a new server is a new game, the side
  of a serve says how many points the game has had, a game ends at four points and two clear (or at a golden
  point), and the sets must come out as the final score that a player typed. `scorebox.py` draws nothing when
  that check fails, when a point of the reel is not in the log, or when the reel and the log name different
  winners. The box is an overlay on the finished reel, so a score that is proven later costs no new render.
- **The first point log proved two sets of four, and the check said where the rest fails.** Six readers of
  frames (a model that looks at sheets of frames and listens to the two recorders, one reader for each sixth of
  the match) wrote the log of the second match: 183 points in 30 games. The typed score has 30 games too.
  - Sets one and two agree with the typed 6-3 and 6-2: 17 games, 102 points, every serve from the side that the
    count gives. Five scores that a recorder heard ("two-one", "30-40", "three-two" and two more) agree with
    the log at their moments. `scorebox.py` drew the box on the reel's four points of these sets
    (`MISSING=skip`).
  - Set three does not agree. It has the seven games of a 6-1, but the winners read four to three, one game has
    eleven points and one stops at 40-15. So no box there.
  - Set four first read four games to two. Told of the conflict, its reader looked again at larger frames and
    changed three points; the set now reads 6-0. A reading that changes after the reader knows the wanted
    answer is weak proof. It is used for nothing yet.
  - Two readers disagreed on who served one point, and the fixed order of servers settled it. The readers
    also corrected the reel four times: a server at the wrong end, a high ball that landed 1.9 s later than a
    person had measured on frames (the ball was above the crop), a net-cord winner whose end came 0.9 s after
    the sound that was taken for it, and a last serve by another player.
    A time that only one reading supports is not yet a fact.
  - The players used advantage in the first two sets and a deciding point at 40-40 later. `score_log.py`
    tries both rules for each game.
  - A player then checked the third set by eye, on a page with one clip for each point (41 clear answers).
    The readers had 12 of those 41 winners wrong: seven of ten is not enough for a score. Most wrong ones were
    balls that went out, into the fence or into a player's own glass. With the player's answers the set came
    out as the typed 6-1 with no fault, and one game had eleven points: advantage two times, then a deciding
    point at the third deuce. `score_log.py` knows that rule now.
  - The page showed the log's fixed score at first, and the player could not use it: a corrected point did not
    change the points after it. The count must follow each answer at once, and a game is a run of serves by
    one player. "The same player still serves, so the game is not over" was the player's own check, and it
    found the faults faster than any confidence number.
  - One answer of the player did not fit the rules either (a game that stopped at 40-40). The frames showed a
    racket that touched the ball before it went out. The rules check the person too.
  - The cost: about 400,000 tokens for each reader, and about 100 minutes for the match when all six read at
    once. That burst reached the usage limit of the account. This is far too much for every match.
- **The score is counted backwards from what is sure** (`score_engine.py`, `score_rows.py`; the owner, 21 November
  2026). A new server is a new game, and the typed set score says how many games each pair won. The engine takes,
  for a set, the way to give every point a winner that ends each game on its last point, gives each pair its games,
  and agrees with the reader as much as it can. Measured on the third set of the second match against a player's
  answers for all 43 points: the readers alone had 32 of 43 points and 4 of 7 games right; the engine had 34 of 43
  points and 7 of 7 games. So the games and the sets of the box are sure, and the point score is not. `score_rows.py`
  gives a point score only where every valid count of the game agrees (102 of 182 moments of that match), and
  `scorebox.py` draws sets and games alone for the rest. The players did not call the score aloud: of 43 points, the
  recorders heard no score before a serve.
- **The side of the serve counts the points, and it does not care who won** (`score_engine.py`, 21 November 2026).
  The first point of a game is served from the right, and the side changes with each point. Two serves in a row
  from one side mean that a point is missing between them. The reader's log of the fourth set had three such
  places. Two were points that nobody had written down: one a player had to add by hand, and one made a 40-AD
  read as 40-40, so a clip of the seventh reel had the title "Deciding point" on a point that was not one. The
  third was a row that a player later called "not a point". The engine now puts an unseen point where the sides
  ask for one, and `score_rows.py` keeps it in the count. A game with a serve from the wrong side for its place
  gets no point score. The winners did not show these faults: the sets, the games and the last point of each
  game all agreed before.
- **Who won the point, with no person: six signals give 61%, and 95% is far away** (`winner.py`, 27 November
  2026). The owner wants the score, the winner of each point and the numbers in the full reel with no person. The
  question was whether a detector can reach 90% to 95% (`score_decode.py simulate2`: 95% gives a correct score on
  screen nine times in ten). Measured on match2, local files only:
  - *The split.* Fitted on sets 1 and 2 (102 points; the labels are engine8's winners, which came from the frame
    readers and the count, so about eight in ten are right). Measured once on held-out points: all 43 points of set 3
    (a player's answers, `points-S3-owner.json`) and the 8 points of set 4 that a player confirmed (confidence 1.0
    in engine8). The direction of each reaction vote and the recorder of the near half were chosen on sets 1 and 2.
  - *Each signal on the 51 held-out points* (right of the points where it votes): the last bounce in the 1.5 s
    before the dead ball, "that half lost", 15 of 24 (62%); the last hitter lost, 26 of 47 (55%); the last hit
    stayed in its half or crossed, 22 of 38 (58%); the pair that walks further from the net in the 5 s after the
    point won (`ident.json`, one picture a second), 29 of 44 (66%); the partners who come closer won, 23 of 39
    (59%); the recorder of a half heard more words and sounds in the 2 s after the point (Scribe), 13 of 17 (76%).
    On sets 1 and 2 the bounce had 32 of 40 (80%); why it fell on the held-out sets is not known yet.
  - *Combined* (a logistic sum, fitted on sets 1 and 2; cross-validated there set against set, 70%): 31 of 51 (61%).
    Saying "the winner of the set won every point" gives 34 of 51 (67%) on these sets, so the detector alone is
    worse than a guess from the set score. No point reaches a chance of 0.95; 48 of 181 reach 0.8.
  - *The count* (the next serve's server and side) gives no winner of a point by itself. It forces the last point
    of each game and every point of a game of four: 15 of the 51 held-out points, all right when the games are right.
  - *The engine with the detector as its reader:* set 3 has 27 of 43 points right (63%; the readers gave 34) and 5 of
    7 games (the readers gave 7 of 7); set 4 (0-6) has all 7 matched sure points and all 6 games, because a 6-0 set
    forces every game. `score_rows.py` gives a point score at 18 held-out moments, and 3 of them are right.
  - *A game is sure only by its margin.* The typed set score says how many games each pair won, not which: in a 6-1
    set any of the first six games can be the one game of the loser. `score_engine.py` now writes `game_margin`: the
    extra cost of the cheapest count that gives the game to the other pair. The two wrong games of set 3 had 0.16
    and 0.5; the readers' right games 1.5 and more. `honest.py` shows the games only when every game has log(19) or
    more, a point score and a forced winner only inside a sure game. With the detector: 16 of 30 games are sure, so
    the box shows the sets only; 7 winner lines on held-out points, 7 right; 9 point scores, 7 right. With the
    readers: 27 of 30 games, 9 winner lines (9 right), 15 point scores (15 right).
  - *What would raise it, in the order of the gain we expect.* (1) The files of a point end 1.5 s after the dead ball:
    the reaction is cut off. Keep 6 to 8 s after it, with poses of both ends at 10 pictures a second. (2) The ball
    at the far end and the kind of the end (net, out, glass, second bounce): most errors of the frame readers were
    balls out or into a glass. (3) The words of the recorders, not their number ("yes", "sorry", "out"), with the
    list of words that a call is mistaken for. (4) A person for the points that the count does not force and the
    detector is not sure of: today that is most of a match (133 of 181 points are below a chance of 0.8). Without
    (4), a full reel can show the sets, the sure games and the forced winners, and nothing else.
  To repeat: `flight.py <allball> <allwalk> flight.json`; `winner.py feats engine8.json flight.json <allwalk>
  ident.json feats.json` (with `SCRIBE` and `PHONE`); `winner.py fit feats.json engine8.json 1,2 weights.json`;
  `winner.py measure feats.json weights.json <truth>`; `winner.py points ... points-det.json`; then
  `score_engine.py` and `score_rows.py` on it. Weights on match2: bounce 1.07, voice 0.61, partners 0.47, away 0.46,
  crossed 0.05, hitter -0.04. The serve and the dead moment of each point still come from the readers' files.
- **A recogniser writes the nearest common sentence, not the padel word** (21 November 2026). A player shouted
  "Golden" before the last point, and a person who watched the reel heard it. Five recognisers did not (Scribe,
  Whisper turbo, Whisper large-v3, Parakeet, and Voxtral, a model that answers questions about a sound), on three
  microphones, with the voices taken out of the hall sound first (Demucs) and without. A picture of the sound
  showed the shout on all three microphones, so the recording has it. Three recognisers wrote the same words
  for it: "Go ahead, I'll take it". With score words as a hint, Whisper wrote "forty, forty, forty" and repeated
  the hint on clips with no call. Asked to choose one call of six, Voxtral gave the same letter for 23 of 30
  clips. All five wrote a sentence spoken beside the microphone right. So the count gives the context that the
  ear does not have: at 40-40, "I'll take it" before the serve is the receiver's choice at a deciding point. A
  heard word stays a check on the count, and a check needs a list of the words that a call is mistaken for.
- **A highlight is chosen by what the players did after it, then read in the picture** (`cand7.py` is in the work
  folder of that reel, not here). Every point got a number from the recorders' transcript in the seconds after the
  ball was dead (a laugh, a shout, a cheer, words) and from the rally length. The point a player later named "should
  have been a highlight" came out sixth of 188 with no help. Two readers then described the 18 best clips frame by
  frame: 7 were "in", 9 "maybe", 2 "out", and one of the "out" clips had been in the reel before. A clip of the reel
  before that the owner called boring had no reaction in the picture.
- **A moment late in an ordinary rally starts late** (`"start_t"`). The rally before a blooper is the boring part.
  The clip starts about 4.5 s before the ball is dead, so the title has time, and `"serve_t"` stays the true serve.
- **The crowd answers in the slow look, and a funny clip gets a jeer** (`CHEER_AT=slowmo`; the owner). After the
  point the players talk and laugh, and that is the best sound of a reel of friends. A cheer file is used once in a
  reel, so twelve clips need twelve sounds.
- **The drop of the music lands on a click, and the click is before the dead ball** (`music.py`; the owner's idea,
  21 November 2026: "time the drop with a sudden hit or smash"). The quiet start of the track plays under the
  opening, and the beat starts again from its first bar on one hit of each clip: the serve of a full rally, the last
  hit of a clip that starts late. The time of the plan is a reader's time and can be 0.8 s off, so the hit is set on
  the sharpest click near it (the sound above 2 kHz). The first rule took the loudest click within a second: in one
  clip that was the ball in the fence after the point, when the winner line was on the screen. A far serve is
  quieter than a ball that rolls into a fence. A track of a free model (`modal/music.py`, MusicGen, licence for
  use that earns no money) had 93% of its energy under 60 Hz, which a phone does not play: a layer one octave up
  is made from the bass. A moving average over 11 million samples with `np.convolve` did not end in ten minutes;
  `uniform_filter1d` needs a second.
- **A track that a person likes on headphones is not the track that the numbers like** (22 November 2026). The
  first track was 32 kHz and had 93% of its energy under 60 Hz, and on a phone speaker it sounded "narrow and
  hollow". A stronger open model (`modal/music_long.py`, ACE-Step 1.5, 48 kHz stereo, four minutes in one
  piece) gave four takes with a warmer balance by every measure. The owner then heard the first track on
  headphones: "the best track of all". The measure said what a phone can play, not what a person likes. A new
  take goes to a person's ears before a reel is built on it. `music.py` got two things from this round: the
  music waits for the announcement of the opening and comes in with the first bar of the drop played backwards
  (`MIXIN`), and a full-length track moves on one section at each hit (`SECTION`).
- **A reel on the store is not a reel a player can see** (23 November 2026). The eighth reel was on the
  store for a day, and the player who opened his match in the app found a field for a YouTube link. The
  store has no public address: a file there plays for nobody until something serves it. `modal/serve.py` is
  that thing: one web function that answers `GET /r/<token>/<name>.mp4` with the part of the file a phone
  asks for (a phone will not play a film from a host that cannot give parts), and a daily job that deletes
  a reel after 30 days and a player's video after 7 (since 19 December 2026 it keeps every reel: the owner, "Stop the deletion
  for reels"; a folder in `reels/` with no .mp4 in it is not a reel and still goes after 30 days). It was checked with the real file: the first megabyte
  and a part near the end equal the local file, a wrong token and a path that climbs out both answer 404,
  and the whole 65 MB file comes in 1.2 s. A reel is finished when `POST /api/admin/match-reel` has put it
  on the match page, not when `render.py` ends. Storage is not the limit: the store costs nothing for the
  first 1 TiB a month and $0.09 a GiB after that (Modal's price page, 23 November 2026), deleted files
  are billed for up to four more days, and a match video is 44 GB.
- **A film of 44 GB reaches the store in parts, and the two sides share no secret** (`modal/serve.py`, `up`;
  23 November 2026). Modal gives a web function 150 seconds and 4 GiB for one request, and a browser on
  another site cannot use the redirect that lifts the 150 seconds. So the page sends parts of 32 MB, three
  at a time, asks first which parts are there, and `assemble` joins them on another machine. `up` is one
  machine at most: a machine sees its own writes at once and another machine's only after a reload, so two
  machines would each hold half of the parts. The ticket is signed by Kicksmash with its Ed25519 key and
  read here with the public half. Checked on a test deployment with a test key and a real file: 401 for no
  ticket, another upload's ticket, a ticket past its time and a changed ticket; 409 for a finish with a
  part missing; 413 past the ticket's size; the joined file equal to the source by its SHA-256. A test
  deployment has its own name (`REELS_APP`) and is stopped after the test: it carries the daily delete job
  too.
- **An iPhone converts a film before a web page gets it, unless the film comes from Files** (23 November
  2026, read in WebKit's own change note, not tested on a phone). When a page asks for a file and the player
  chooses a video from the photo library, WebKit transcodes it to H.264 "for compatibility"; its change of
  2024 that stopped this for pictures kept it for video. A film of 44 GB does not come out of that in a time
  a player waits. From the Files app the page gets the file as it is. So the card says on an iPhone: save
  the video to Files first, then choose it from Files. That copy needs the film's size a second time, which
  is why a link from the player's drive stays a way of its own. A camera app that records into Files would
  need no copy; nobody has tried one here.
- **The fast reel's cut is the lab page's cut** (`public/lab/rf-core.js`, 23 November 2026). The Rally Finder
  page could already read a film's sound in the browser, find the rallies and copy their samples into a new
  file with nothing decoded or encoded but the sound. Its sound reader lived in the page's own script; it
  moved into the core between the two markers, and the page gave the same hits and rallies before and after
  with each of its three decoders (WebCodecs, ADTS, M4A) on a film of 100 seconds. The match page loads the
  generated file only when a player chooses the fast reel. The sound alone finds fewer points than the
  engine (104 of 182 in the match of 18 November), and it cannot give the score: the card says so with
  crosses, and the full reel stays first.
- **The phone's cut of an HEVC film flashes back after a join** (24 November 2026, a 90-minute iPhone
  film). The fast reel's cut copies the stretches without decoding, and the frame numbers of HEVC
  (its picture order counts) then repeat across a join: ffmpeg says "Duplicate POC", and 0.3 to 0.8 s
  of the stretch before shows again a few seconds after five of seven joins. `fast_reel.py` finds each
  flash (two jumps in the picture less than 1.5 s apart, where the picture after the second matches
  the one before the first) and cuts it out. The cutter itself still needs the fix.
- **"No music" is the reel before `music.py`, not a quiet track.** The owner, 23 November 2026: "add the no
  music, I will add my own". A player who puts a song on the reel inside Instagram or TikTok needs the reel
  with its own sound only: the hits, the voices, the crowd. `music.py` is the last step and writes a new
  file, so the file `render.py` wrote is that reel. The reel flow keeps both when a player has a track, and
  only the first when the player chose "No music".
- **A number over a head needs a stretch where the tracker holds that player.** A heart rate stood over a
  player in one clip of the sixth reel, and went away with that clip. Back in every clip, the first try put it
  after the dead ball: the tracker had the player for 8 of 110 frames there, and no bubble came. The plan now
  takes, in each clip, the longest stretch of 1.6 s or more in which the player is followed with no gap of
  0.45 s, after the name tags; 8 of 11 clips have one. A clip with no such stretch has no number.
- **Many short jobs go to many machines** (`modal/trackall.py`). The tracker needs 3.6 s for a second of
  video. For the 182 points of a match that is two hours on one machine, and here it was 80 points in two
  hours, because renders shared the processor and the disk filled once. One machine for each point gives the
  same file (equal sightings and boxes on a test point). The session's own disk is about 40 GB and the store
  is not a drive of it: work that makes large files belongs where the store is attached.
- **A sharp sound and a moving arm are not a hit** (22 November 2026). For a card of numbers, every sharp sound
  of the phone that a recorder confirmed was given to the player with the fastest wrist, and two such hits in a
  row by the two pairs made a "shot" with a time, a distance (the players' places on the court, from their feet
  and a map of five measured court points) and a speed. An independent reader then checked the 30 best
  candidates on 1,300 frames: 4 were right, and none of the 14 fastest. The sound was a bounce or the glass,
  the time was 0.2 to 0.5 s off, or the second player never hit the ball. The best "shot" had 365 km/h. So no
  speed and no reaction time went on the card. What passed its test: the numbers of the score engine (games in
  a row, breaks, games at 40-40, points won on serve), the longest rally, and a heart rate from a watch
  (`cards.py`). The distance a player ran did not pass either: the tracker held a player for 45% to 73% of the
  play, and each player for a different share. A speed needs the ball in the picture, and a distance needs
  every sighting of a person, also one without a name.
- **A distance needs every person, and a name by elimination** (`walk.py`, `court_map.py`, 22 November 2026).
  The tracker held a player for 45% to 73% of the play: it keeps a sighting only when it can name it, and it
  drops a person who stands still (a rule against spectators). `walk.py` keeps every person on the court ten
  times a second with no name. A half of the court has two players, so two chains by nearest place are enough,
  and a chain takes its name from the tracked player at its boxes; the other chain is the partner. Result: 93%
  to 95% of the play for each player, and 99.1% of the name votes agree with their chain. Two faults on the way:
  the place of a foot comes from a map of five measured court points (the first map, from guessed numbers, put
  the service line 140 pixels off), and two boxes on one person made the chains change places (a "sprint" of
  28 km/h). What is not proven: the total is within about 10% between sensible settings, but a waiting player
  shows 0.18 m/s at both ends, and two players move 24% and 31% more at the far end than at the near end, the
  other two 8% and -1%. Without a walk of known length there is no proof of the 10%. One player who walks the
  lines of one half before the match (40 m) gives that proof.
- **A speed is a time between two known places, and a reader checks both ends** (`ball_places.py`, `flight.py`,
  `modal/strip.py`, 22 November 2026). The camera file at 4K and 60 pictures a second shows the ball in almost
  every picture: `ball_places.py` found its candidates for all 182 points on Modal in 10 minutes. What failed
  after that, in the order it failed:
  - *One camera does not see depth.* A fit of a free flight reads the depth from the bend that gravity gives.
    Spin changes that bend. The fit put a smash 0.9 m short and a drive 3 m short, with a stated error of 1 km/h.
    So a speed is the distance between two places that are known without the fit (a hitter, a bounce on the
    floor, the net), divided by the time between them.
  - *A far player is known to about 1 m.* One pixel of the working video is 0.17 m at the far service line, and
    the foot of the box and the ankle points differed by 1.5 m. A shot from the far end has an error near 10%
    for that reason alone. A shot from the near end has about 5%.
  - *A chain that starts late makes a shot too fast.* With the first picture of the chain as the hit, the list
    began with 388 km/h. The hit must be seen: a ball that came from another direction, at the same player.
  - *"Down, then up" is also a low volley.* The candidate with the smallest stated error (3%) was a volley that the
    code took for a bounce. Of eight candidates the reader confirmed two as the code had them.
  - *The first clear picture of the ball is not the hit.* The first hand measure of a drive took it for the hit and
    was 0.26 s late. With a path that was 1.6 m too long, that gave 73 km/h for a drive of 52 km/h, and the number
    went on a card. The rule: `flight.py` gives candidates; `modal/strip.py` cuts the pictures around each end; a
    reader who does not know the expected number names the picture of the contact; then the speed is computed.
  Checked this way: a smash of 84 km/h (10.2 m in 0.434 s, far hitter, 76 to 93), a drive into the net of 75 km/h
  (8.8 m in 0.425 s, near hitter, 70 to 79), a drive of 52 km/h, an overhead of 50 km/h. The time between two hits
  ("quickest hands") has no checked value yet: the shortest one that the code found ended in the net.
- **A number that passed the check goes to the app through one door** (22 November 2026). The app keeps the
  numbers of a match in `match_stats` and shows them on the match page, on "My stats", on the public
  profile and on the club's board. The door is `POST /api/admin/match-stats` with the operator's bearer:
  `{ "code": "<the match code>", "stats": [{ "player": "<first name or id>", "kind": "fastestShot",
  "value": 84, "margin": 0.1 }, { "player": "…", "partner": "…", "kind": "gamesInRow", "value": 8 }] }`.
  The kinds are in `src/lib/domain/matchStatKinds.ts`. The door refuses a number with a margin above
  0.10, and a heart rate of a player who switched off "Keep my heart rate". The match must exist in
  the app. A filmed match with no match page gets one first, through `POST /api/admin/played-match`
  (the four players by the id of their record, the two pairs, the sets): the public API refuses a join
  to a match that is over.
- **A stopped `modal run` leaves its machines running** (22 November 2026). A ball job was stopped on this
  side and started again. The 60 machines of the first run went on, the second run got 40, and Modal
  sent a mail: "reached the limit of 100 containers". Stop the app by its name (`modal app stop <id>`)
  and look at `modal container list` before a second start.
- **A second reader of the finished file finds what the builder stopped seeing** (21 November 2026). One helper
  with no knowledge of the builder's opinion read 513 frames of the eighth reel against the notes on the seven
  before it. The score box was right in all 22 readings. Four faults were real and had been in the file for three
  versions: an empty dark box beside the logo (a venue with no name still got its box), a name tag under the score
  box, a label that named one player on a close look at another, and a title of 28 seconds over a line of 27. Give
  the reader the facts of each part and one sheet of frames for each, and ask for the second that proves a fault.
- **A part of the reel is as old as the code that drew it.** `reel_points.py` built a part again only when its
  plan had changed. Two corrections in the drawing code then reached two parts of thirty, and the run said nothing.
  The frames of an old part showed it. A part is now built again when `render.py` or `gfx.py` is newer than it.
  One day later the same fault came back in another form: a card with a new tile kept its old film, because
  the plan of a card names only a picture file, and that name had not changed. A part is now also built again
  when a picture that its plan names is newer, and a card's picture is written only when it is not the same.
- **A full disk cuts a segment short and says nothing at the next build.** The renderer died on a full disk, and
  two segments stayed as files with no end. A segment that exists is not made again. Before a build is started
  again after "No space left on device", remove the segments written last (`ffprobe` says "moov atom not found").
- **One more replay moves the number of every segment after it.** The old numbered files stayed in the folder, and
  the score box and the cheers read the folder: a reel of 4 minutes was counted as 6. `reel_points.py` now removes
  the numbered files that its plan does not use.
- **A flash-back starts before its jump** (24 November 2026). `fast_reel.py` finds a flash-back as two jumps in the
  picture. A person who cut five of them by eye started each one 3 to 17 frames (at 60 a second) before the first
  jump: the picture drifts from the clip to its echo before it jumps. The detector now cuts 0.3 s more before each
  flash (`FLASH_LEAD`, never before its join), and its five ranges hold the person's five.
- **The HDR curve is the slow part of the clean file, and a seek after a join is not the same film** (24 November
  2026). On a machine with 16 processors the decoder read the 4K HEVC clips at 140 pictures a second, and the HLG
  to normal-video curve (`zscale`, `tonemap`) did 22 a second: 13 minutes for 200 s. A seek into an HEVC film that
  the phone joined without decoding does not give the pictures (or the flash-backs) of a decode from the start. So
  `clean_part` decodes from the start on each of ten machines, and keeps only its own tenth for the curve and the
  encoder: 333 s for the whole step.
- **One clip of the phone is one near pair** (`who.py`, 24 November 2026). In each clip, two people in one frame at
  the near end are two people; then the clips join into four tracks by clothes and looks, and the two people of one
  clip never join. On the clips of two matches with other pairs, every near sighting went to the right person
  (checked against the labels a person checked for the eighth reel: 1,047 of 1,047). Clustering all near sightings at once
  into four groups put the two women together (purity 0.87).
- **A name comes from every way to name the four, not from the best face** (`who.py`). The faces knew two players
  of four (a gallery of 18 November); the pairs of two matches named the other two; a model of men and women agreed
  (0.02 and 0.98). The share of the best way among all ways is how sure the names are: 1.00 for all four. A gallery
  name that differs by one letter ("Jon", "John") is the same entry; a lookup by exact name found one face of two.
  The far end is named the same way, clip by clip, with three voices (26 November 2026). The look (DINO) and the
  colour of the shirt agreed in 2 or 3 clips of 8 by the old rule, because the look stayed inside its dead zone:
  0.002 to 0.074 in all eight clips, while the colour gave 0.08 to 0.80. The third voice is man or woman (CLIP): the
  near end reads each track (0.02, 0.98, 0.05, 0.98 for the four players), and the far person's own small crops read
  -0.96 to +0.95 against that, in the direction of the colour in all six clips where it spoke. It needs no "sex" in
  the request, and it is silent for two women or two men. A clip gets far names when two voices or more speak and none
  disagrees: 7 of 8 clips, every one right on a sheet of the named far sightings; the eighth (two women, colours 0.08
  apart) got none. One pair at the far end wore the same green, and the colour still split them (0.61 to 0.80): the
  shirt is not the whole outfit. Single sightings can still be wrong (3 of 16 on the sheet of the weakest clip), so
  `track.py` names a far tracklet only from three in four of the labelled sightings it passes through.
  **On an exact court one clear voice is enough when no other voice speaks against it** (`who.far_verdict`, 24 December 2026): the shirts 0.15 or more to one side, where 0.08 is enough beside a second voice.
  In nine clips of two films the shirts gave 0.24 or more; for two players in black they gave 0.06, 0.07 and 0.11, and there the clip gets no far names. There the guard of the names (below) is the second check.
- **The names on the film's own court, and the guard of the names** (`court.py`, `look_guard.py`, 24 December 2026). `court.py` reads the exact court of the film for each time (`court.at(t)`), so a small turn of the phone does
  not move a player out of the court. The first film's coarse numbers called most far players "outside". Its detector tiles go down to the lower edge of the picture; before, boxes piled up at the lower edge of a tile (Y 949 px).
  With no exact court everything is as it was.
  **Who is on the court** (`court.At.proven`, `track.on_court`). A far tracklet gets a name only when the feet of half of its samples or more are proven inside the lines: at the lower edge of the box, and also 5 px higher and
  5 px to each side. (A person behind the far glass looks as if they stand on the last metre of the floor.) On 12 clips the real far players have a share of 0.53 to 1.00, and spectators 0.00 to 0.07. A sample at a time
  without a camera proves nothing, and that stretch has no far name (`no camera`). A person beside the near half gets no name either, also when a side edge of the picture cuts the box: its lower edge is in the picture then, and only a box that the lower edge cuts says nothing about the feet. The guard looks only at tracks that passed this, so a spectator is never "the partner".
  **The guard** asks of each track, in windows of 0.4 s to each side (7 detector pictures), whether the shirt looks like the one of the player whose name it has, or like the partner's. Where it looks like the
  partner's, that stretch loses its name and stays in the file as a track without one (`guard` in `tracks/cN.json`: `id`, `from`, `to`, `why`). It never gives a name. The limits, with what they rest on (12 clips with names that were checked by eye):
  - `SEEN` 0.17: two partners whose shirts are nearer than this look the same to it. The pairs in black are 0.06 to 0.14 apart, all others 0.24 to 0.86. The difference is a median with its sign, so noise alone gives nothing.
  - `SURE` 5: the difference must be 5 times its own error. The pairs that differ have 31 to 99 times.
  - `AGREE` 0.9 and `TINT`: this end and the near end must agree on the direction of the difference (the cosine). The pairs that differ have 0.98 to 1.00, two in black 0.80 to 0.83. When the light turns the direction round, there
    are no names: right ones and exchanged ones look the same then.
  - `PAIR_0` 0.0: both partners are in the picture, and the difference between them is compared. Right names gave +0.32 or more in 6,811 windows; an exchanged pair gives the same with a minus.
  - `ONE_0` -0.5: only one of them is in the picture, and the light can change a shirt. Right names gave -0.47 or more in 610 windows.
  - `VOTE_1` 3.9: at the near end the votes of the near model count too, for partners in like shirts.
  - A far pair whose shirts look the same to the guard ("blind") gets no names on the exact court, whatever `who.py` says. No name is better than a name that nothing can check.
  - **A far name counts only after a check** (`look_guard.unchecked`). After the two far players came close (half a box width), after a hole of more than 0.4 s in the track, and after the partner went out of the picture, the
    name comes back at the first window that shows both of them and says so. Cost on the 12 clips: held far time 95.8 to 92.4% (IMG_7788) and 49.4 to 49.0% (IMG_7705). The largest piece is 7 s in which the partner was not seen.
  What it cannot do: an exchange under 0.4 s goes through (the median of the window does not see it); of a longer one up to 0.5 s can stay at the far end and 0.9 s at the near end (seldom: 0.01 to 0.03 s in the mean); two near
  partners in like shirts are checked only by the model that also named them; and when two shirts of one colour differ in lightness alone, light that turns this round is not seen.
- **The pictures at 3 a second must carry their true time** (24 November 2026). With the fps filter they were 0.17 to
  0.25 s after their listed time, and a portrait cut from the 4K file at the listed time showed the fence where the
  player had stood. They are now every 10th picture of the working copy. The working copy itself drifted 0.12 s from
  the 4K file over ten pieces; it is now every second picture of pieces with an even count.
- **A serve from the camera end is a pose, and the sound before it may be a ball fetched** (`fast_points.py`,
  `pose_serve`, 26 November 2026). One clip opened with 10 s of a player who juggled a ball, sent it over the net,
  walked to the back glass for another and came back. The phone heard hits, the ball finder saw flights in her hands,
  and there was no pause of 6 s, so the clip started 10 s before the serve. Foot speed, the place on the screen and
  free flights did not separate the fetch from play. The serve itself did: the server stood still behind the service
  line for a second (feet within 0.03 of her height), bounced the ball, swung under the shoulders (2.9 heights a
  second) and ran to the net, while her partner stood still at the net. That signature fired once in eight clips, at
  that serve (113.88; the contact is at 113.8 on the frames). Looser limits (still 0.25, swing 1.5) fired inside two
  rallies too, so the limits are not loose. It is used only 2.5 s or more after the sound's first hit. A serve from
  the far end is not seen this way.
- **A phone behind the glass hears half of the hits** (`fast_points.py`). A click 6 dB over its own half second finds
  the first and the last hit of most rallies within 0.6 s of a person's times; a fixed level over the clip's median
  found two hits in a rally of 33 s. A clip can hold two points, and the softer sounds after a point (a ball picked
  up) are hits to the ear of the code: the last shot is the last strong click (9 dB).
- **The detector uses four threads** (`det.py`). A machine with 16 processors ran it no faster; four processes on four
  quarters of the frames took 149 s instead of about 230.
- **A Modal function must see the same secrets on both sides.** A dry run without the operator's secret listed one
  secret where the machine expected two, and every machine failed at its start ("Function has 4 dependencies but
  container got 3"). A dry run now gets an empty secret in that place.
- **The portrait: the largest face is the worst face** (`portrait.py`, 25 November 2026). The rule of `faces.py`
  (face width, sharpness, eyes apart) chose the player nearest the camera, and near the camera a player is in a
  stroke: the opening of 24 November showed a racket swung across a face, in motion blur, from below, and a hand in
  the hair. `portrait.py` scores every near sighting of each player in all clips. First the pose at 3 a second:
  upright, the hands down and away from the face, nobody in front, slow, room for the cut-out. Then the face: frontal
  or three-quarter, the head level. Then the best eight moments of each player again in the 4K file, every second
  frame of 0.4 s: sharp, no motion blur (the structure tensor of the face), the eyes open, the mouth not open in a
  shout, good light, the face like the player's other faces (SFace). Each test is a factor from 0 to 1, so no match
  is left without a portrait (since 24 December 2026 one test is hard: the face must surely be the player's). The portrait is cut from that 4K frame itself, so no second search for the face. On the
  clips of 24 November three of four portraits became a smile to the camera; the fourth looks down. The faces are
  smaller (50 to 80 pixels wide in 4K against 130 to 160), so a portrait is a little softer. `PORTRAIT_SHEET` writes
  the candidates with their three weakest tests: look at it after a change of a weight.
- **Look at the frames.** Every fault above was found on a sheet of frames, after the numbers looked good
  (99% on held-out seeds while the far names were close to random).
- **Say what the model saw before you say what it cannot do** (CLAUDE.md order 12, 29 November 2026). The serve
  reader, the six readers of the point log, the running-score trial and the one-sheet serve trials all read the
  1920×1080, 30 fps proxy in frames of 480 px (a sheet of 2880 px, which the API shrinks to 2576). The film is
  3840×2160 at 60 fps. Their verdicts ("winners 7 in 10", "a running score from frames is not possible", "a small
  model cannot find a serve") were taken as limits; they were limits of the input. A detail check reads native-pixel
  crops of the camera file, each image at most 2576 px on the long side.
- **Two pictures are not a test of resolution.** Native 4K and 1080p crops of the same regions, two images a point
  (the far half at four moments, the near half at one), gave 23 of 44 winners in both arms and no answer with a
  confidence of 0.8: five moments do not show how a point ended. A test of resolution needs the moments too.
- **Roteo is the same model with three limits** (`serve_reader.py`, 29 November 2026): a body over about 4.5 MB gets
  413 (its developer: 4 MB on api.roteo.ai; so the reader keeps only the newest sheets, `prune`); 429 with a retry-after of 1 to 3 s from about two requests at a
  time (so two clips at a time and eight retries); any user agent but Claude Code's gets 403 until its fix. On the same
  bytes it bills 24 input tokens more than Anthropic. On the 24 marked clips it read as well as Anthropic (11 right,
  3 wrong each), at about a quarter of the cost.
- **The serve reader reads the 4K film** (30 November 2026). A sheet is either the whole frame at 1/6 with a grid
  every 480 px, or a box the model chooses at its real 4K pixels, up to 60 fps. Only the newest sheets that fit the
  provider's budget stay in the conversation (`prune`), so a 4K sheet of 1.2 MB never meets Roteo's 4 MB limit. On the
  24 marked clips: the serve time within 0.05 s in 12 of 20 serves, against 7 from the 1080p proxy; 14 right and
  4 wrong answers, against 11 and 3. Roteo's `x-roteo-cost-usd` header is the real charge: 78% of the price table.
- **One pixel at the far service line is about 7 cm of court** (`court_find.py`'s camera of a whole film, 4K). At the
  near service line 10 cm is 27 px; at the far one, 1.5 px. A close serve at the far service line cannot be called
  from a phone behind the near glass at any resolution; a close one at the near line can, at 4K. The 1080p court fit
  puts the near service line about 4 px (1.5 cm) off at 4K; a fit to the 4K lines alone brings it to 1.5 px but
  trades focal length against the camera's place, so the 4K fit needs the band and the walls too.
