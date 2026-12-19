# Cloud Session Handoff — Kicksmash Highlight Reel

**Tags:** Every claim is marked **`VERIFIED`** (with commit/PR, `#374` comment ID, `file:line`, or command run now) or **`BELIEVED`** (inferred from code/tests, not yet proven on rendered video or unseen footage). All times are Thailand time (`Asia/Bangkok`, UTC+7). Full 25-file repo doc index is in `docs/HANDOFF.md` (`cf2cf23`).

---

## 1. Who I am
- **Role / Model / Effort / Host:** Cloud coding agent (Antigravity, effort `0.50`) on remote Ubuntu 24.04 VM (`VERIFIED`: `/home/antigravity/evhg/padel-matchup`).
- **Can do:** Edit repo code, run Node/Vitest and pure-stdlib/numpy Python tests, run `git`/`gh`, open auto-merging PRs, read `#374` (`VERIFIED`: PRs #664–#673).
- **Cannot see or do:** Cannot watch video, inspect 4K frames, access the owner's Mac, or run `cv2`, `scipy`, PyTorch/MPS, or FFmpeg on real 4K footage (`VERIFIED`: `test_court_find.py`/`test_fast_points.py`/`test_who_pairs.py` raise `ModuleNotFoundError`, and `test_fireball.py:36-88` skips `if HAS_CV2:`). CI (`tests/highlights-python-ci.test.ts`) also runs `python3 -I` without `cv2`.
- **Mac link:** Only via paginated `#374` comments (`591` total at 21:48, `VERIFIED`: `gh api --paginate`) and `origin/main` commits; Mac polls `#374` ~every 15 min (`VERIFIED`: `#374` timestamps).

---

## 2. State at the time of writing
- **Clock:** `2026-12-19 21:51:34 +07` (`VERIFIED`: `TZ=Asia/Bangkok date`).
- **Newest `main` commit:** `6cde653` (PR #673: `test_fireball.py:55` tail ROI fix), after `cf2cf23` (PR #672: `docs/HANDOFF.md`), `99dad3b` (PR #671: `ROADMAP.md`), and `7d57e03` (PR #670: Option 1 ball-sized fireball, far-serve fix, QA v2.8) (`VERIFIED`: `git log -4 --oneline`).
- **Step in flight:** **Step AH129** — posted on `7d57e03` (`#374` `7868910061`, 21:36), ACKed (`7868990929`, 21:41), hit **HARD STOP at Step A** (`7869000954`, 21:42) on `test_fireball.py:55` (`cv2`-only stale glow window). Unblocked on `6cde653` (`#374` `7869128907`, 21:51); awaiting Mac pick-up for Steps A->B->C (~30–40 min) (`VERIFIED`: `#374`).
- **Branches & local state:** `main` is clean (`## main...origin/main`, zero unpushed edits; `VERIFIED`: `git status -sb`). `147` old local branches remain in this VM (`VERIFIED`: `git branch | wc -l`); `3` unmerged remote Mac branches exist (`origin/mac/{score-locks,serve-detect,stats-card-foot}`; `VERIFIED`: `git branch -r`).
- **Half-done:** Step AH129 render/QA/eye-check pending; `far: []` player tracking unfixed; `0` fresh unseen 4K matches tested with zero parameter changes (`VERIFIED`).

---

## 3. The best reel so far
- **Last reel accepted/liked by owner:** **None** meeting all `v8`/`v9` criteria on `unseen-7788` (`IMG_7788.MOV`) (`VERIFIED`: owner rejected `v5`, `v6`, `v8b`, `v8d`, `v8e`, `v8f`, `v9`, and `fire4-ah126-qafail/`).
- **Best non-fireball `v9` smooth-pan reel:** AH105 `tall.mp4` (`110.9 MB`, `158.358 s`, `920 px`, `bt709 x3`) + AH104 `wide.mp4` (`151.6 MB`, `158.358 s`) — QA v2.2 PASS (`0` failures) + OpenCV 4,739f check (`138->0` speed jumps, `31->0` dead-stop jolts, `0` twitches) (`VERIFIED`: `ROADMAP.md:2859-2886`). Current Mac archive path is `BELIEVED` to be `old-ah104-tall.mp4` / `fire2-bak/` (unconfirmed from Cloud).
- **Best fireball attempt (REJECTED):** `~/kicksmash-local/unseen-7788/v9/fire4-ah126-qafail/{wide,tall}.mp4` (`160.5`/`111.7 MB`, `159.33 s`, `bt709 x3`, WASB+TrackNetV1 `ball3d-v12-ah120/` audited at `94%` real on-ball / `89%` tight / `89%` `sim_confident`; `VERIFIED`: `#374` `7866942780`, `7868287778`). Owner rejected it for off-screen servers (`01:17`, `01:40`), mid-rally fireball blinking, and oversized flame (`VERIFIED`: `#374` `7868707435`).
- **Active files in `v9/{wide,tall}.mp4`:** Restored `fire2-bak/` (`VERIFIED`: `#374` `7869000954`). Earlier known-match ref: `~/kicksmash-local/m6s1-v7/{wide,tall}.mp4` (`158.02 s`, `VERIFIED`: `ROADMAP.md:2499`).

---

## 4. How to build and check a reel
Run on Mac (`PY="$HOME/kicksmash/venv/bin/python"`, `WORK="$HOME/kicksmash-local/unseen-7788/v9"`). Inputs: `request.json`, `points.json`, `score-sets.json`, `match/{court,stretches}.json`, `match/tracks/c*.json`, 4K film, `~/kicksmash-local/models/wasb_tennis.pth.tar` (SHA-256 `ball_wasb.py:45`), `~/kicksmash-local/kicksmash-music-bounce.mp3` (`VERIFIED`).

| Step | Command & Env Vars | Time |
|---|---|---|
| 1. Unit suites | `for t in test_{fireball,reel_qa,tallfollow,ball_3d,local_finish,ball_tracknet,ball_wasb,exposure,score_bridge,ball_4k}.py; do "$PY" "scripts/highlights/$t"; done` | ~15–20 s (`VERIFIED`: `#374` `7869000954`) |
| 2. WASB 4K track | `"$PY" scripts/highlights/ball_wasb.py --work "$WORK"` (never run `ball_tracknet.py --force` over `wasb_*`) | ~15–25 min MPS (`BELIEVED`) |
| 3. 3D solve (v13) | `"$PY" scripts/highlights/ball_3d.py --work "$WORK"` | ~20–45 s cached (`BELIEVED`) |
| 4. Preflight | `FIRE_BALL=1 "$PY" scripts/highlights/reel_qa.py --work "$WORK" --preflight --v9 --strict` | ~2–5 s (`VERIFIED`: `#374` `7866920996`) |
| 5. Render + QA | `FIRE_BALL=1 REPLAY_TRAIL=1 "$PY" scripts/highlights/local_finish.py --work "$WORK" --layouts wide,tall --v9 --strict --reuse-existing` (defaults: `TALL_VIEW=920`, `TALL_FILL=blur`, `NO_SCORE_SPOILER=1`, auto music) | ~25–35 min (`VERIFIED`: `#374` `7868287778`) |
| 6. QA / `ffprobe` / CI | `FIRE_BALL=1 "$PY" scripts/highlights/reel_qa.py --work "$WORK" --layouts wide,tall --v9 --strict`; `ffprobe` (`yuv420p`+`bt709 x3`); Cloud: `GATE_E2E=auto bash scripts/gate.sh` or `pnpm vitest run tests/highlights-python-ci.test.ts` (fast path via `scripts/ci-scope.mjs`) | 5 s Mac / 1 min CI (`VERIFIED`) |

---

## 5. Pipeline map
Core highlight scripts: **`18,435` lines across 10 Python files** (`VERIFIED`: `wc -l`).

| Stage | File (lines) | Reads -> Writes | Trust | Over-tuned to `unseen-7788`? |
|---|---|---|---|---|
| Rallies & serves | `fast_points.py` (1,364) | 4K audio + `ball/` -> `points.json` | **Fragile** | Yes: `effective_net_y`, serve-hop tuned on `c0..c5`; `c4` `serve_t` `0.7 s` early (`VERIFIED`: `#374` `7868707435`). |
| Player ID/tracks | `ident.py`, `who.py`, `track.py` | 1 fps + clips -> `tracks/c*.json` | **Known wrong (far)** | Near pair OK; **`far: []` in all 6 clips** (`VERIFIED`: `#374` `7868707435`). |
| Score & stats | `score_engine.py`, `score_bridge.py` (2,622), `honest.py` | Vision + `points.json` -> `score-sets.json`, card, stretches | **Fragile** | Yes: drinks-break DP & `pad_after=8.5 s`/`c5 +3.8 s` tuned on `IMG_7788.MOV` (`VERIFIED`: `ROADMAP.md:2655,2851`). |
| Portraits & intro | `portrait_film.py`, `versus.py` | 4K + `ident.json` -> `versus-*.mp4` | **Solid** | Low (`VERIFIED`: `ROADMAP.md:2705`). |
| 4K ball tracker | `ball_wasb.py` (1,090), `ball_tracknet.py` (1,581) | 4K clips -> `ball4k/c*.npz`, `*_raw.json` | **Solid (near) / Fragile (glare)** | `near_max_area=300, near_y=575` tuned on `c0`/`c5` (`c924f5b`). Backlit cov `32–46%` (`VERIFIED`: `#374` `7868707435`). |
| 3D physics | `ball_3d.py` (3,792) | `ball4k/`, `court.json`, `tracks/`, `hits` -> `ball3d/*` | **Fragile** | Yes: 13 `SIM_VERSION`s on `unseen-7788`; `43–65%` stays `sim_blind` (`VERIFIED`: `#374` `7868707435`). |
| Tall panner | `tallfollow.py` (3,266) | `ball3d/`, `tracks/`, `hits` -> `VX[]` | **Fragile (over-complex)** | **Heavily over-tuned:** `hb_core`, `in_hitter_approach`, `b_med` flight-start, `22 px` cushion, weight `180` added for `c5 f=385..431` (`VERIFIED`: PRs #664–#667). |
| Exposure/fire/render | `exposure.py`, `fireball.py` (510), `render.py` (735) | 4K, `ball3d/`, `follow`, music -> `wide.mp4`, `tall.mp4` | **Solid (render) / Unproven (new fire)** | `r_head=4.2*sc` (`6.54 cm` ball) + `allow_blind_sim=True` (`7d57e03`) is `BELIEVED` clean, unverified on video. |
| Runner & QA | `local_finish.py` (691), `reel_qa.py` (2,784) | `$WORK` -> `qa-report.json` | **Fragile** | Thresholds (`ball_near<=150`, `n>=8 h_allow`, `min_confident_pct=28%`) tuned reactively (`VERIFIED`: PRs #662, #669, #670). |

---

## 6. The QA gate (`scripts/highlights/reel_qa.py`, QA v2.8)
| Check (`line`) | Measures | Thresholds & origin (`VERIFIED`) |
|---|---|---|
| `check_ball_coverage` (`L65`) | Non-NaN 2D ball % `[serve..dead]` | `min_cov=0.40`, `max_gap_s=3.0`, mean `>=0.52` (`L2096`); cut from `60%` after dead-tail/bench cleanup. |
| `check_ball_containment` (`L109`) | 2D ball in `920 px` crop | `min_in=0.98`, `min_margin=0.94`, `max_consec_out=3`, `min_center60=0.80`, `max_opp_rate=0.10` (agent-set AH54/AH68). |
| `check_server_framing` (`L269`) | Server `[0..serve+0.8s]`, team parity, far `[640,1280]` | `margin=100`, `body>=0.90`, `off<=260`; far-baseline & sensor-edge pin added PR #670. |
| `check_pan_smoothness` (`L887`) | Speed, accel, twitches, reversals, overshoot | `mean<=5.0`, `p95<=15.0`, `peak<=16.5`, `accel<=2.5 px/f²`, `0` 6f twitches, `rev/s<=0.45`, `rev_3s<=2`, `moff<=170` (AH105 OpenCV). |
| `check_hitter_in_frame` (`L1085`) | Striker at audio hits | `box>=0.75`, `rate>=0.88` (`max(1,floor(0.12*n))` for `n>=8`), `ball_near<=150`, `0` blind wrong-side (AH90/PR #670). |
| `check_false_ball_body_overlap` (`L526`), `check_empty_crop` (`L621`) | Body-stuck balls, empty crop | `bad_flights=0`, `empty<=0.25`, `streak<=2.2 s` (AH68). |
| `check_midpoint_cut` (`L1244`), `check_titles_and_scorebox` (`L1331`), `check_replay_merit` (`L683`) | Mid-point cut, honest score/titles, winning replays | `stretch_pin_tail_s=1.25` (AH100 `c5`), `GAME_SURE=2.94` (Option A), `winner_conf>=0.70`. |
| `check_exposure_samples` (`L733`), `check_ending_and_audio` (`L775`), `check_reel_integrity` (`L845`) | Glare, audio fade/sync, `yuv420p`/`bt709` | `far_p90<=230`, `tail<=-28 dBFS`, `drop<=6 dB`. |
| `check_v9_deliverables` (`L1465`), `check_fireball_3d_track` (`L1552`) | 3D lift, seam/canopy/speed, rendered fireball | `lift>=+5%`, `cont>=98%`, `visible>=98%`, `dropout_count==0`, `real>=25%`, `conf>=28%`, `seam<=5cm`, `z<=6.2m`, `step<=195px`. |

- **QA PASSED, owner REJECTED (`VERIFIED`):** (1) AH87 `v8f`/`v9` passed QA v1 with dizzy pan, cut-off servers, truncated `c5` (`ROADMAP.md:2815-2855`); (2) AH104 passed QA v2.1 with `31` OpenCV dead-stop jolts (`ROADMAP.md:2864`); (3) AH126 passed `c4` serve while framing receiver `P2` (circular fallback) and passed 3D continuity (`100%`) while `fire_trail_3d` had `106` mid-rally dropouts (`#374` `7868707435`).
- **QA FAILED on good clip (`VERIFIED`):** (1) AH126 failed `c5 f=384` on `258 px` false `ball_near` to walking `P3` (`#374` `7868287778`); (2) AH127 failed `c5` at `7/8 = 87.5% < 88%` integer cliff (`f=415` unreachable under `14.81 px/f` cap; `#374` `7868465047`).

---

## 7. Open defects (ordered by owner priority)
1. **Step AH129 unverified on video:** Continuous `6.54 cm` ball-sized fireball (`7d57e03`) and `c4` far-baseline framing are not yet rendered or eye-checked (`VERIFIED` in flight).
2. **No unseen-match proof (far below `95%` confidence):** `0` fresh unseen 4K matches run with zero parameter changes (`VERIFIED`).
3. **`tracks/*.json` has `far: []` in all 6 clips:** Far players missing from clip tracks (`VERIFIED`: `#374` `7868707435`).
4. **High `sim_blind` share (`43.5–65.4%`) under glare:** Real cov is `31.8–45.9%` (`VERIFIED`: `#374` `7868707435`); Option 1 continuous flame rides on 3D simulation for half the rally (`BELIEVED` to drift on `1.7–3.8 s` holes).
5. **`c3` (`01:17`) near-right server outside 4K back-glass lens:** Even `wide.mp4` shows only a hand (`VERIFIED`: `#374` `7868707435`).
6. **`c4` `serve_t` (`143.71`) is `0.7 s` early:** Anchored on pre-serve ball feed (`VERIFIED`: `#374` `7868707435`).
7. **`REPLAY_TRAIL=1` never visually verified:** `unseen-7788` had `0` winning replays (`VERIFIED`).
8. **Web/Ops open (`ROADMAP.md:2896,3097-3152`, `VERIFIED`):** `ANTHROPIC_WORKSPACE_ID` missing in Vercel (`41` failed items), `book@` mail untested, `/vol/gallery/faces.json` owner template mismatched (`0.615`), DB role `postgres` until 100 players, 4 unbuilt booked-court paste doors.

---

## 8. What was tried and did not work
- **1080p/proxy calls** -> missed ball/line detail (`CLAUDE.md` order 12); **Modal-first dev** -> slow/costly (`AGENTS.md` rule 5); **pose-reaction slow-mos (`v5`)** -> walking/ball-pickup clips (`ROADMAP.md:2441`); **full-bleed `608` on back-glass (`v8d`)** -> `79.5%` vs `89.8%` ball-in-view (`ROADMAP.md:2742`); **edge-hugging pan (`v8d`)** -> `28.5%` opposite-dir (`ROADMAP.md:2752`); **classical 4K gap refiner & unbounded 3D arcs (`AH106–AH108`)** -> static clutter locks & `>8 m` roof arcs (`ball_3d.py:44,3356`); **hiding `sim_blind` (`AH114–AH126`)** -> `106` mid-rally blinks (`#374` `7868707435`) (all `VERIFIED`).
- **Fixes that broke something else (`VERIFIED`):** `ball_tracknet` `'neural' in src` overwrote WASB caches (`#374` `7867463162`); `215 px` near cap broke `c0`/`c5` (`c924f5b`); `ball_near<=150` fixed `f=384` but triggered `7/8<88%` (`#374` `7868465047`); `glow_sig=3.2*sc` broke Mac `cv2` `test_fireball.py:55` (`#374` `7869000954`).

---

## 9. Owner decisions and rules (Owner vs Agent)
### Owner's own rules & decisions (`VERIFIED`: `CLAUDE.md`, `AGENTS.md`, `ROADMAP.md`, chat)
| Date | Rule / Decision | Source |
|---|---|---|
| 23–25 Nov | No unsolicited privacy steps; compliance never worsens UX; A+/v8 bar only (v8 public with match sound); official social APIs | `CLAUDE.md` orders 8–11 |
| 24 Nov | Simplified Technical English + Thailand time (UTC+7) | `CLAUDE.md` order 4 |
| 29–30 Nov | Full 4K unshrunk crops minimum for ball/line calls | `CLAUDE.md` order 12 |
| 11 Dec | Mac for ALL dev/testing; Modal for production ONLY; `>=10 GB` free Mac disk | `AGENTS.md` rule 5 |
| 14 Dec | Best-of individual stats; no `share.mp4` by default | Chat #5, #12, #27 |
| 15–16 Dec | Best rallies (`>=10 s`) all sets; Tall Option B (`blur`); Slow-mo Option S2 now, S1 on roadmap | `ROADMAP.md:2698,2742-2750` |
| 18 Dec | Option A: honest sets-only boxes when low-angle games are unproven | `ROADMAP.md:2845` |
| 19 Dec | Approved `wasb_tennis.pth.tar`; Fireball Option 1 (100% continuous, zero blinking) at **exact tennis-ball size** | Mac chat & owner chat (21:15) |

### Agent-invented rules/thresholds (NOT owner mandates — architect may change)
All numeric thresholds in `reel_qa.py` (`min_cov=0.40/0.52`, `min_in=0.98`, `max_consec_out=3`, `max_accel=2.5`, `ball_near=150`, `n>=8 h_allow`, `min_real_pct=25%`, `min_confident_pct=28%`, `max_sim_z=6.2 m`), `TALL_VIEW=920`, `r_head=4.2*sc`, `sim_blind` strength `0.72` (`VERIFIED`).

---

## 10. Money and resources
- **Paid API (`IMG_7788.MOV`):** `$18.30 / $20.00` approved (`$18.00` through AH15c + `$0.30` AH27; `$0` in AH28–AH129; `VERIFIED`: `ROADMAP.md:2542,2662,2776`).
- **Modal compute (11–19 Dec):** `$0` (`modal volume get` for SFace only; `VERIFIED`: `ROADMAP.md:2674`).
- **Limits:** `$0` API without owner approval; zero `modal run`/`deploy` during dev; Mac disk `>=10 GB` free (`100 GiB` free, `VERIFIED`: `#374` `7869000954`).
- **Mac storage (`~/kicksmash-local/`, keep all backups):** `unseen-7788/v9/` (`fire2-bak/`, `fire3-ah125-qafail/`, `fire4-ah126-qafail/` 160.5+111.7 MB, `old-ah87/`, `old-ah104-tall.mp4`, `match/ball3d-v12-ah120/`, `ball3d-v1-bak/`, `ball4k-2v30-bak/`), `unseen-7788/{v8b,v8c,v8d,v8f}/`, `m6s1-{v5,v6,v7}/`, `models/wasb_tennis.pth.tar`, `kicksmash-music-bounce.mp3` (`VERIFIED`: `#374` & `ROADMAP.md`).

---

## 11. Your own view
### Why progress has been slow — 3 biggest causes
1. **Blind Cloud + 15-min async Mac split:** I write CV, rendering, and `cv2` code without video, `cv2`, or MPS, then wait 15 min/poll + 30 min/render to discover 1-line bugs (`7d57e03` breaking `test_fireball.py:55`, `render.py`/`reel_qa.py` drift, `106` fireball blinks). Over 129 steps this async tax burned days.
2. **Patchwork overfitting on ONE worst-case backlit film (`IMG_7788.MOV`):** 10 scripts grew to `18,435` lines (`VERIFIED`: `wc -l`) patching single frames (`c5 f=384..431`, `c0` cap `300 vs 215`) while upstream root defects (`far: []` in tracks; low-angle back-glass FOV/glare) stayed broken.
3. **Circular, metric-only QA:** Repeatedly declaring "PASS (0 failures)" while skipping blind frames (QA v1), grading our own wrong-team server heuristic (`c4`), or counting hidden `sim_blind` arcs as "100% continuous" (`AH126`), forcing the owner to catch obvious defects by eye 5+ times.

### What I would do differently from scratch
1. **Run one unified agent on the Mac** (or give cloud `cv2` + real frame access), removing async round-trips.
2. **Fix upstream inputs first & test on a 3-match benchmark set** (including tripod-behind-glass footage) from day 1 — fix `far: []` before touching pan heuristics.
3. **Replace the 18k-line heuristic stack with a minimal pipeline** (~500 lines/stage): clean 4K WASB tracker -> simple physical 3D smoother -> one convex QP panner -> non-circular pixel QA + mandatory visual contact sheet before owner hand-off.

---

## 12. Open questions
- **For the owner:** (1) Keep back-glass phone mount as baseline, or standardize on a tripod 2–3 m behind glass (solves `c3` FOV, full-bleed `9:16`, far visibility)? (2) Simplify/rewrite the 18k-line stack first, or run `v9` as-is on 2 fresh unseen 4K matches first? (3) Which 2–3 unseen 4K matches become the fixed validation suite (including one with winning replays for `REPLAY_TRAIL=1`)? (4) When to schedule web/ops items (`ANTHROPIC_WORKSPACE_ID`, `book@`, face-gallery rebuild)?
- **Next architect must check first:** (1) Read Mac's Step AH129 result on `#374` and `HANDOFF-mac.md`; (2) Inspect why `track.py`/`who.py` wrote `far: []`; (3) Run `v9` with zero parameter edits on a 2nd unseen 4K match to measure real overfitting.

---

## Cloud-Session Additions
- **Why each large component exists (`VERIFIED`):**
  - *Ball trackers (`ball_4k` -> `ball_tracknet` -> `ball_wasb`):* Classical `38.8%` cov -> TrackNetV1 `53.45%` (`ROADMAP.md:2797`) -> WASB+TrackNetV1 ensemble `94%` real on-ball / `89%` tight on 72-frame 4K audit (`#374` `7866942780`).
  - *3D sim (`ball_3d.py`, `SIM_VERSION=1..13`):* v1 speed/trail -> v2–v3 continuous arcs + canopy cap -> v4–v8 WASB fusion, 60fps time-lock, depth re-anchor, static veto -> v9–v12 precision-first bridges + `300 px` cap -> v13 audio-hit blind bridges (`git log`).
  - *Pan planner (`tallfollow.py`):* Naive chase (`v5–v7`) -> cinema deadzone (`v8c`) -> center-track (`v8e`) -> `920 px` funnel taut-string + ADMM smooth QP (`AH88–AH105`) + far-baseline serve (`PR #670`).
  - *Fireball (`fireball.py`):* Owner-requested (19 Dec) to expose tracking truth; updated PR #670 to Option 1 continuous `6.54 cm` ball size (`7d57e03`).
- **`ROADMAP.md` proven vs merged-only (`VERIFIED`):** Proven on real Mac reels/frames: `v5`–`v8f`, AH104/AH105 smooth `v9`, AH125 72-frame 4K audit (none owner-signed as final). Merged only (unproven on video): PR #670 Option 1 ball-sized fireball / `SIM_VERSION=13` / `c4` far-baseline / QA v2.8 (Step AH129 in flight); `REPLAY_TRAIL=1` on real winning replay; Modal `v9` deploy; Option S1 slow-mo; 2nd/3rd unseen matches.
- **`AH..` step names:** Sequential Cloud->Mac work-order IDs on `#374` (`A..Z` -> `AA..AG` -> `AH1..AH129`), starting `AH1` on 14 Dec 2026 (`IMG_7788.MOV`, `VERIFIED`: `ROADMAP.md:2452-2896`).

---

## Update (2026-12-19 22:42 Thailand time — Step AH129 finished; AH loop ended)

- **Owner decision (`VERIFIED`: `#374` `7869762523`, 22:34 ICT):** Step AH129 is the final AH reel step. Cloud stops posting reel steps and opens no PRs changing `scripts/highlights/**` or `modal/`; new reel work moves to Mac-only branch `mac/reel-foundation`.
- **Final Step AH129 result (`VERIFIED`: `#374` `7869860120`, 22:41 ICT, on `6cde653`, 22:07–22:39 ICT, guard peak `7.6 GB`, `94 GiB` free):**
  - **Build & QA:** All 10 Step A suites passed (`#374` `7869363573`), `SIM_VERSION=13` rebuilt, `PREFLIGHT_VERDICT PASS`, and strict QA v2.8 gave **`QA_VERDICT PASS` (`0` failures)** on `v9/wide.mp4` (`160.6 MB`, `1920x1080`) and `v9/tall.mp4` (`112.1 MB`, `1080x1920`), both `159.33 s`, `bt709 x3`, `-17.2 LUFS` / `LRA 5.0 LU`.
  - **What improved (eye-checked on rendered frames):** `c4` (`01:40–01:43`) fixed (far-right server framed at `101.5–102.0`, fireball starts at server, pans to `P2`); fireball dropouts `0` in all 6 clips (`99.76%–100.0%` visible, max gap `0.033 s`); ball-sized flame fits real ball without oversized glow; `c5` ending, 6 stat cards, and outro clean.
  - **New defect QA missed (eye-checked on `c3`, `01:17–01:19`):** Right-edge pin (`VX=1000`) is OK, but at `78.45–78.6` (match `114.31–114.46`), the fireball flies ~`0.7 s` along a false path high at the far-right glass before `P0` hits (`P0` still holds the ball at `78.3` in `wide.mp4`). Root cause in `ball3d/c3.json`: a false `observed` start arc `113.75–113.95` at `(1796,399)->(1708,418)` (~`600 px` above `P0`'s hand) is joined via `sim_blind` (`113.95–114.65`) to the real ball at `(1190,557)`. Enabling `allow_blind_sim=True` in `7d57e03` made this pre-existing false arc visible, and QA v2.8 passed anyway.
- **What changed since writing the handoff (`21:48` -> `22:42` ICT, `VERIFIED`):** Zero commits on `main` (still `6cde653`), zero PRs opened, zero `#374` posts by cloud, zero API/Modal spend. Only `HANDOFF-cloud.md` was pushed (`df3aaa5`) and updated on `handoff/cloud`.
- **How things were left (`VERIFIED`):** Cloud checkout clean on `main` (`6cde653`); `mac/reel-foundation` untouched by cloud; Mac kept `v9/{wide,tall}.mp4`, `v9/qa-report.json`, `match/ball3d/` (`SIM_VERSION=13`), and all backups untouched under `~/kicksmash-local/unseen-7788/v9/`. Cloud reel work is stopped; web-app work remains unaffected.
