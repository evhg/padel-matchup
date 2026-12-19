# Kicksmash Session Handoff — State, Decisions, Failures, Roadmap, Docs & Lessons

**Snapshot time:** 19 December 2026, 21:43 Thailand time (UTC+7)
**Repository:** `evhg/padel-matchup` (`main` at `99dad3b`; latest code PR #670 at `7d57e03`) `[VERIFIED: git log]`
**Coordination thread:** GitHub issue `#374` (latest cloud command: Step AH129, comment `7868910061`, posted 21:36 Thailand time) `[VERIFIED: gh api]`
**Privacy rule (`AGENTS.md` rule 5):** Never put player names, club names, secrets, images, or video in git commits, pull requests, docs, or `#374`. Use match IDs (`m6s1`, `unseen-7788`), clip IDs (`c0..c5`), and player track IDs (`P0..P3`).

### Evidence Tag Legend (Required on Every Claim)
- **`[VERIFIED]`** — Directly confirmed by code inspection, automated test runs, `ffprobe`, OpenCV measurements, native-4K visual eye checks, or recorded Mac/CI outputs on `#374` and `main`.
- **`[BELIEVED]`** — Inferred from unit tests, design math, or code changes, **not yet proven** on a real rendered Mac reel or a brand-new unseen 4K match.

---

## 1. Current State — Best Reel So Far, File Locations & Exact Commands

### 1.1 Which Reel Is Best So Far?
- **No unseen-match reel has received owner sign-off as meeting ALL v8/v9 criteria yet.** `[VERIFIED: owner watch feedback through 19 Dec 2026]`
- **Best non-fireball `v9` smooth-pan reel (`unseen-7788`, 18–19 Dec 2026):**
  - **Step AH105 `tall.mp4` (`110.9 MB`, `158.358 s`, `1080x1920`, `920 px` crop, `bt709 x3`) + Step AH104 `wide.mp4` (`151.6 MB`, `158.358 s`, `1920x1080`, `bt709 x3`).** `[VERIFIED: Mac AH104/AH105 reports & ROADMAP.md]`
  - Passed `PREFLIGHT_VERDICT PASS (0 issues)` and `QA_VERDICT PASS (0 failures)` under QA v2.2; Mac OpenCV phase correlation across all `4,739` frames confirmed `>8 px/f` 1-frame speed jumps `138 -> 0`, dead-stop `>12 px/f` jolts `31 -> 0`, and `0` twitches. `[VERIFIED: Mac AH105 OpenCV measurement]`
  - *Caveat:* Uses the older TrackNetV1 `ball3d` (pre-WASB) and predates the Option 1 fireball and `c4` far-serve fix. `[VERIFIED: git history & #374]`
- **Closest fireball `v9` render (`unseen-7788`, 19 Dec 2026 — NOT accepted):**
  - **`~/kicksmash-local/unseen-7788/v9/fire4-ah126-qafail/wide.mp4` (`160.5 MB`) and `tall.mp4` (`111.7 MB`), `159.33 s`, `bt709 x3`, synced `kicksmash-music-bounce.mp3`.** `[VERIFIED: Mac AH126 report]`
  - Built on the WASB-HRNet + TrackNetV1 2-view native-4K ensemble (`ball3d-v12-ah120/`), which passed the **72-frame native-4K 3-strip visual audit**: `34/36 (94%)` real on-ball (`<=55 px` 4K), `32/36 (89%)` tight (`<=24 px`), `2/36` no-ball locks, `32/36 (89%)` `sim_confident` (`66/72 = 91.7%` combined). `[VERIFIED: Mac AH125 Step B eye check]`
  - **Rejected by owner watch + Mac AH128 diagnostic** due to: (a) `106` mid-rally `sim_blind` fireball dropouts (`visible = 34.6–56.5%`), (b) oversized fireball (`r_head=7.5*sc`), and (c) `c4` (`01:40`) centering on near receiver `P2` instead of far-right server. `[VERIFIED: owner feedback & Mac AH128]`
- **Best earlier non-fireball `v7` reference on the known 4 Dec match (`m6s1`):**
  - `~/kicksmash-local/m6s1-v7/` (`wide.mp4` `158.02 s`, `tall.mp4`, best-of-only stats card verified by eye, `112–134 s` far-court pan drift fixed). `[VERIFIED: ROADMAP.md Steps AH6–AH11]`
- **Currently active files in `~/kicksmash-local/unseen-7788/v9/{wide,tall}.mp4`:**
  - Restored from `v9/fire2-bak/` (previous pre-AH125 fireball reels, `cmp` identical) after Mac AH127 stopped at Step B; waiting for Step AH129 to replace them once QA v2.8 passes. `[VERIFIED: Mac AH127 & AH128 reports]`

### 1.2 Exact File Locations on Erik's Mac (`~100 GiB` free `[VERIFIED: Mac AH127]`)
| Path on Erik's Mac | What Is Stored There | Status |
|---|---|---|
| `~/kicksmash/venv/bin/python` | Local Mac Python venv (PyTorch MPS, OpenCV, scipy, numpy, onnxruntime) | `[VERIFIED]` |
| `~/kicksmash-local/models/wasb_tennis.pth.tar` | Official Apache 2.0 WASB-HRNet tennis/padel ball weights (SHA-256 pinned in `ball_wasb.py`) | `[VERIFIED]` |
| `~/kicksmash-local/kicksmash-music-bounce.mp3` | Soundtrack auto-discovered by `local_finish.discover_music_file()` | `[VERIFIED]` |
| `~/kicksmash-local/unseen-7788/v9/` | Active work folder (`points.json`, `score-sets.json`, `qa-report.json`, `wide.mp4`, `tall.mp4`, `match/`) | `[VERIFIED]` |
| `~/kicksmash-local/unseen-7788/v9/match/ball4k/` | Cached 2-view native-4K WASB+TrackNetV1 ensemble detections (`wasb_*` tag; never overwrite with TrackNetV1) | `[VERIFIED: Mac AH126]` |
| `~/kicksmash-local/unseen-7788/v9/match/ball3d-v12-ah120/` | 72-frame native-4K audited `SIM_VERSION=12` 3D arcs (`94%` real on-ball / `89%` tight / `89%` `sim_confident`) — **keep untouched** | `[VERIFIED: Mac AH125/AH127]` |
| `~/kicksmash-local/unseen-7788/v9/fire4-ah126-qafail/` | AH126 rendered `wide.mp4` (160.5 MB) + `tall.mp4` (111.7 MB) + `qa-report.json` — **keep untouched** | `[VERIFIED: Mac AH126/AH128]` |
| `~/kicksmash-local/unseen-7788/v9/fire2-bak/` | Pre-AH125 backup `wide.mp4` + `tall.mp4` — **keep untouched** | `[VERIFIED: Mac AH127]` |
| `~/kicksmash-local/unseen-7788/v9/fire3-ah125-qafail/` | AH125 Step C failed reels — **keep untouched** | `[VERIFIED: Mac AH125]` |
| `~/kicksmash-local/unseen-7788/v9/old-ah87/` & `old-ah104-tall.mp4` | Earlier `v9` builds — **keep untouched** | `[VERIFIED: ROADMAP.md]` |
| `~/kicksmash-local/unseen-7788/v9/match/ball3d-v1-bak/` & `ball4k-2v30-bak/` | Pre-WASB backups — **keep untouched** | `[VERIFIED: Mac AH127]` |
| `~/kicksmash-local/unseen-7788/{v8b,v8c,v8d,v8f}/` | Earlier `v8` reel versions — **keep untouched** | `[VERIFIED: ROADMAP.md]` |
| `~/kicksmash-local/m6s1-{v5,v6,v7}/` | Earlier 4 Dec match reel versions — **keep untouched** | `[VERIFIED: ROADMAP.md]` |

### 1.3 Exact Commands to Render, Test & Check

#### A. On Erik's Mac (ALL testing, preflight, rendering, QA — ZERO `modal run` / `modal deploy`)
```bash
# 0. Pull latest main and check disk (>= 10 GB free required!)
git checkout main && git pull --ff-only origin main
df -h ~

# 1. Run all 10 highlight Python unit test suites hermetically (NO HOME override)
PY="$HOME/kicksmash/venv/bin/python"
for t in test_fireball.py test_reel_qa.py test_tallfollow.py test_ball_3d.py \
         test_local_finish.py test_ball_tracknet.py test_ball_wasb.py \
         test_exposure.py test_score_bridge.py test_ball_4k.py; do
  echo "=== $t ===" && "$PY" "scripts/highlights/$t"
done

# 2. (Only on a brand-new match or if ball4k/ needs WASB rebuild) Run 2-view native-4K WASB+TrackNetV1 ensemble
WORK="$HOME/kicksmash-local/unseen-7788/v9"
"$PY" scripts/highlights/ball_wasb.py --work "$WORK"

# 3. Solve/refresh continuous 3D trajectories (SIM_VERSION=13, ~25 s from cached ball4k/)
"$PY" scripts/highlights/ball_3d.py --work "$WORK"

# 4. Run 2-second strict preflight BEFORE any 30-min render (QA v2.8)
FIRE_BALL=1 "$PY" scripts/highlights/reel_qa.py --work "$WORK" --preflight --v9 --strict

# 5. Full local Mac render + automatic pre-render preflight + music auto-discovery + strict QA v2.8 (~25-30 min)
FIRE_BALL=1 REPLAY_TRAIL=1 "$PY" scripts/highlights/local_finish.py \
  --work "$WORK" --layouts wide,tall --v9 --strict --reuse-existing

# 6. Standalone post-render strict QA v2.8 (5 s)
FIRE_BALL=1 "$PY" scripts/highlights/reel_qa.py --work "$WORK" --layouts wide,tall --v9 --strict

# 7. Verify codecs (must show yuv420p + bt709 x3 on both files)
for f in "$WORK/wide.mp4" "$WORK/tall.mp4"; do
  echo "=== $f ==="
  ls -lh "$f"
  ffprobe -v error -show_entries stream=codec_type,width,height,pix_fmt,color_space,color_transfer,color_primaries,duration:format=duration -of json "$f"
done
```
`[VERIFIED: all flags and entry points checked against local_finish.py, ball_3d.py, ball_wasb.py, reel_qa.py]`

#### B. On Cloud / Devbox (CI checks & `#374` coordination)
```bash
# Fast highlight Python pure-stdlib (-I) + vitest CI suites (~20 s)
for f in test_local_finish.py test_reel_qa.py test_ball_3d.py test_score_bridge.py; do
  python3 -I "scripts/highlights/$f"
done
pnpm vitest run tests/highlights-python-ci.test.ts tests/score-bridge.test.ts tests/rules.test.ts

# Full web/DB gate (required before pushing any non-highlight/non-doc PR)
GATE_E2E=auto bash scripts/gate.sh

# Read latest #374 comments (ALWAYS paginate!)
gh api --paginate /repos/evhg/padel-matchup/issues/374/comments \
  --jq '.[] | "\(.id) \(.created_at) \(.body | split("\n")[0])"' | tail -n 10
```
`[VERIFIED: executed on devbox in PR #669, #670, #671]`

---

## 2. What Is Known to Be Broken & What Was Tried and Failed

### 2.1 Known Broken / Unresolved Defects Today
| # | Defect / Gap | Status | Details & Evidence |
|---|---|---|---|
| 1 | **Every `tracks/*.json` on `unseen-7788` has `far: []`** | `[VERIFIED: Mac AH128]` | Only the near pair is stored in per-clip track files; far-court players are untracked. PR #670 safely frames the whole far baseline `[640, 1280]` on untracked far serves (`c4`), but individual far-player tracking still needs to be restored in `track.py`/`who.py`. |
| 2 | **`c3` (`01:17`) near-right server stands outside the 4K back-glass camera lens** | `[VERIFIED: Mac AH128 4K eye check]` | Even in `wide.mp4`, `P0` is off screen at `77.0–77.8 s` (only a hand at `(1830, 1000)` shows; enters frame at `78.6 s`). `tall.mp4` is already pinned at `VX=1000` (right edge). Physical camera placement limit — solved by mounting on a tripod behind the glass, not software. |
| 3 | **`c4` `serve_t` (`143.71`) is `~0.7 s` early** | `[VERIFIED: Mac AH128 4K eye check]` | Real far-right serve occurs at `144.4–144.6 s`; `143.31–143.88` is the ball being tossed/fed to the server. With PR #670's far-baseline hold `[640, 1280]` across `[0..serve_f+0.85s]`, the far server at `x≈1020` stays centered across the real serve `[BELIEVED pending AH129 render]`, but `first_rally_chain_start` should eventually reject pre-serve ball-feed arcs. |
| 4 | **`fire4-ah126-qafail/` had 106 fireball dropouts, oversized flame, and wrong `c4` server** | `[VERIFIED broken in AH126; BELIEVED fixed in PR #670]` | Fixed in code (`7d57e03`, PR #670) and unit-tested (`test_fireball.py` 30, `test_reel_qa.py` 77, `test_tallfollow.py` 104, `test_ball_3d.py` 62), **not yet verified on real rendered video** until Mac completes Step AH129. |
| 5 | **`unseen-7788` low-angle backlit Set 1 games cannot all be proved from video (`0/6` deciders `sure`)** | `[VERIFIED: Mac AH99/AH100]` | Far court is only `60–120 px` tall under backlight. Mitigated honestly by Owner Option A (show sets-only when games are unproven; never guess). |
| 6 | **`REPLAY_TRAIL=1` (v9 Approach B comet trail) has NEVER been visually verified on a real winning replay** | `[VERIFIED gap]` | `unseen-7788` honestly has `0` winning replays meeting strict merit/visibility gates. Needs an unseen match with clean near-court winning replays. |
| 7 | **Zero unseen-match first-run generalization proof (`>=95%` goal NOT met yet)** | `[VERIFIED]` | Only 1 unseen match (`IMG_7788.MOV`) has been processed end-to-end, requiring iterative fixes. Confidence on a brand-new unseen 90-min 4K match with zero parameter changes is **not** 95% yet — requires 2–3 fresh unseen matches locally on Mac. |
| 8 | **Web/Ops open issues** | `[VERIFIED: ROADMAP.md]` | (a) `ANTHROPIC_WORKSPACE_ID` missing in Vercel (41 listening items failed since 14 Oct 2026); (b) `book@` inbound Resend mail untested; (c) `/vol/gallery/faces.json` owner template mismatched at `0.615` (`0.256` on true track); (d) production DB still connects as `postgres` until 100 real players (~21 today). |

### 2.2 What Was Tried and Failed (Complete Post-Mortem)
| Version / Step | What Was Tried | Why It Failed (Verified Root Cause) | What Replaced / Fixed It |
|---|---|---|---|
| Early (`Nov–Dec`) | 1080p / proxy frames for line & point-end calls | `[VERIFIED]` Ball/line detail lost on downscale; unreliable winner calls. | Unshrunk native-4K crops minimum (Owner Standing Order 12, 29–30 Nov 2026). `[VERIFIED]` |
| Early (`3 Dec`) | `api.roteo.ai` (4 MB body limit) | `[VERIFIED]` 43/44 point-reader calls hit HTTP 413 despite docs mentioning 32 MB. | Switched code + tests to `media.roteo.ai` (32 MB). `[VERIFIED]` |
| Pre-`v5` (`<11 Dec`) | Prototype iteration on Modal cloud GPUs | `[VERIFIED]` Slow feedback loops and wasted cloud credits on experimental runs. | All testing/fine-tuning on Erik's Mac; Modal for production only (11 Dec 2026). `[VERIFIED]` |
| `v5` (`13 Dec`) | Pose-reaction slow-mo replays + team stats + `share.mp4` | `[VERIFIED]` Slow-mos showed walking/looking/picking up balls; stats missed 2 players; `share.mp4` duplicated `tall.mp4`. | Disabled pose-reaction slow-mos; switched to individual best-of stats; made `share.mp4` opt-in. `[VERIFIED]` |
| `v8b` (`15 Dec`) | Action-clip portrait crops + aggressive pan + `6.8 s` routine clips | `[VERIFIED]` Soft looking-down faces; `13–14` dizzy pan reversals; boring short clips; early Clip 2 start. | `portrait_film.py` (whole-film 4K upright faces); cinema pan; Option 1 best rallies `>=10 s`. `[VERIFIED]` |
| `v8d` (`16 Dec`) | Full-bleed `TALL_VIEW=608` on back-glass mount + edge-hugging taut-string pan | `[VERIFIED]` `608` dropped ball-in-view (`79.5%` vs `89.8%`); edge-hugging pan moved opposite the ball `~28.5%` of the time. | Option B (`TALL_FILL=blur`, later `TALL_VIEW=920`) + center-tracking pan. `[VERIFIED]` |
| `v8e` (`16 Dec`) | Center-tracking pan without automated QA | `[VERIFIED]` Owner found 9 defects (off-screen ball/servers, losing-team replay, backlit glare, abrupt ending). | Built automated `reel_qa.py`, `exposure.py`, `select_v8f_replays`. `[VERIFIED]` |
| `v8f` / 1st `v9` (`17–18 Dec`) | 2-view TrackNetV1 (`53.45%` cov) + QA v1 | `[VERIFIED]` QA v1 skipped 47% blind frames (circular!), checked only point-in-crop at `serve_t`, had no smoothness/overshoot/stretch-pin gates -> dizzy pan, cut-off servers, truncated `c5` passed QA v1! | 6-rule `920 px` corridor panner + QA v2.1 (`check_hitter_in_frame`, full server box, smoothness/overshoot, `stretch_end` guard, `c5 +3.8 s`). `[VERIFIED]` |
| AH104 (`18 Dec`) | Corridor taut-string + causal accel limiting | `[VERIFIED: OpenCV 4739f]` Produced `31` dead-stop `>12 px/f` jolts, `138` speed jumps, `2` twitches. | `_ease_pan` ADMM box-constrained QP + QA v2.2 accel/twitch/whip gates (`0` jolts, `0` twitches). `[VERIFIED]` |
| AH106–AH108 (`19 Dec`) | Classical native-4K gap refiner + unbounded single-arc 3D bridges | `[VERIFIED: 72-frame audit]` Classical refiner locked onto static clutter/players; long bridges arced `>8 m` into roof trusses. | Disabled classical refiner; capped simulated apex `<=6.2 m`; added **WASB-HRNet + TrackNetV1** ensemble (`94%` real on-ball). `[VERIFIED]` |
| AH125 Step C (`19 Dec`) | `ball_tracknet.py` checking `'neural' in src`; omitting `--music-file`; `render.py` re-filtering `ball3d` | `[VERIFIED]` Overwrote WASB `ball4k/` caches (~20 min lost); `-47.3 dB` silent `stats_card`; `c0` serve `VX=314`. | PR #668: preserve `wasb_*` caches, `discover_music_file()`, `render.py` `dw.max()` parity, in-process `PRE_RENDER_PREFLIGHT`. `[VERIFIED]` |
| AH126–AH127 (`19 Dec`) | `ball_near <= 260 px` and `min_framed_rate=0.88` at `n=8` | `[VERIFIED]` `260 px` falsely attributed `c5 f=384` to walking `P3` (`258 px`); tightening to `150 px` hit integer cliff `7/8=87.5% < 88%`. | Kept `ball_near <= 150 px` (PR #669) and aligned `n>=8` miss allowance `max(1, floor(0.12*n))` (PR #670). `[VERIFIED]` |
| AH126–AH128 (`19 Dec`) | Hiding `sim_blind` arcs in `fire_trail_3d`; oversized `r_head=7.5*sc`; circular `check_server_framing` team fallback | `[VERIFIED: owner watch + Mac AH128]` Caused `106` mid-rally fireball blinks (`34.6–56.5%` visible), 4× oversized flame, and `c4` framing near receiver `P2` while QA passed! | PR #670 (`7d57e03`): Option 1 `allow_blind_sim=True`, `6.54 cm` tennis-ball sizing (`r_head=4.2*sc`), `SIM_VERSION=13` audio-hit bridges, untracked far-baseline framing `[640, 1280]`, QA v2.8 rendered-dropout & team gates. `[BELIEVED pending Step AH129 render]` |

---

## 3. Owner Decisions & Standing Rules (With Dates)

### 3.1 Standing Orders (`CLAUDE.md` & `AGENTS.md` — ALL `[VERIFIED]` in git)
1. **Wall clock first, credits second** (standing order 1).
2. **Improve or preserve scalability** — never regress (`AGENTS.md` rule 12, standing order 2).
3. **One-shot autonomy** — stop only for owner decisions: migrations, identity/personal data, behaviour people rely on, outward-facing actions, payments (standing order 3).
4. **Simplified Technical English (ASD-STE100) + Thailand time (`Asia/Bangkok`, UTC+7)** — owner, 24 Nov 2026: *"dont use utc time, we are in thailand"* (standing order 4).
5. **Thank every player whose feedback note ships** + `/built` line & image when visible (standing order 5).
6. **Read production via `/api/admin/sql`, never Supabase MCP** (standing order 6).
7. **Frame owner questions as decisions** — options, pros/cons, recommendation; report facts, don't ask about them (standing order 7).
8. **No unsolicited privacy steps** — owner, 23 Nov 2026: *"Never ever add steps or rules to protect privacy unless I explicitly ask you."* (standing order 8).
9. **Compliance never worsens UX** — owner: *"This is how apps die."* (standing order 9).
10. **A+ / v8 bar only; v8 reels may go public with match sound** — owner, 25 Nov 2026: *"It's erik's friends, remember?"* (standing order 10).
11. **Instagram & TikTok (`@kicksma.sh`):** official APIs only, active agent approves each post, daily summary to owner — owner, 25 Nov 2026 (standing order 11).
12. **Full 4K pixels (3840x2160, 60 fps, unshrunk crops) are the minimum for ball/line calls** — owner, 29–30 Nov 2026 (standing order 12).

### 3.2 Dated Product, Operations & Reel Decisions (`[VERIFIED]` in `docs/DECIDING.md`, `ROADMAP.md`, `#374`)
| Date | Decision | Summary |
|---|---|---|
| 12 Sep 2026 | Product Vision (`docs/VISION.md`) | Stakeholder priority: 1. Coaches -> 2. Players -> 3. Tournament organisers -> 4. Club operators. North star: matches played per week. |
| 23 Sep 2026 | Security at 100 players | Defer `kicksmash` RLS role switch & secret rotation until 100 real players. |
| 24–25 Sep 2026 | Quiet bots & banter | Edit-in-place cards; factual crew-only banter (3+ win streak, 3rd late pull-out in 90d while spot open), never public. |
| 9–16 Oct 2026 | Groups, Notices, Passkeys, Email proof | Groups: names visible, levels hidden, optional Ask to join, no admin role by name alone. Notices: 7 kinds, quiet hours, 90d inbox. Passkeys (Face ID/Touch ID). Code-first email proof. |
| 9 & 25 Nov 2026 | One share button & full export | Single WhatsApp share card in-page (no floating bar); `/api/me/export` holds all player data minus credentials/others. |
| 17 Nov 2026 | Rule 26 deleted | Video hosting / reel players / broadcast overlays are allowed (DECIDING rule 26 removed). |
| 22–24 Nov 2026 | Match stats, filmed reels, lineup fix | Keep all match stats by default (`<=10%` error honesty gate); 30d reel keep / 7d raw video keep; 7d lineup fix window. |
| 11 Dec 2026 | Mac vs Modal & disk floor | **Mac for ALL testing/fine-tuning; Modal for production ONLY.** Keep `>=10 GB` free on Mac disk. |
| 14 Dec 2026 | Stats card & `share.mp4` | **Best-of stats only**, individual player stats; drop meaningless stats ("Longest rally served"); `share.mp4` opt-in only. |
| 15 Dec 2026 | Rally selection (Option 1) | Pick best rallies (`>=10 s`) across all sets; show live game/point score on proven games, honest sets-only on unproven games. |
| 16 Dec 2026 | Tall framing & Slow-mo | **Option B** (`TALL_FILL=blur`, darkened blurred ambient bands) for back-glass mounts; full-bleed `608` only for tripods behind glass. **Option S2** (post-clip 4K 2x slow-mo) now; **Option S1** (inline `0.5x` mid-rally slow-mo) on roadmap. |
| 18 Dec 2026 | Unproven games (Option A) | QA fails only when a mathematically proven game (`GAME_SURE=2.94`) is dropped; honest sets-only accepted on low-angle backlit footage. |
| 19 Dec 2026 | WASB weights | Approved downloading official Apache 2.0 `wasb_tennis.pth.tar` into `~/kicksmash-local/models/`. |
| 19 Dec 2026 | Fireball (Option 1 + ball size) | **Option 1:** 100% continuous fireball across the rally (zero on/off blinking, player/audio-anchored 3D physics across blind gaps, softer strength on long simulated bridges) **at true tennis-ball size (`6.54 cm` diameter)**. |

---

## 4. Open Questions & Anything Currently In Flight

### 4.1 In Flight Right Now (19 December 2026, 21:43 Thailand time)
1. **Mac Step AH129 (`#374` comment `7868910061`, posted 21:36 Thailand time on `7d57e03`):** `[VERIFIED posted; BELIEVED Mac will pick up on ~21:37–21:50 poll]`
   - Runs Step A (10 unit suites hermetically), Step B (`ball_3d.py` `SIM_VERSION=13` + QA v2.8 preflight), and Step C (full `wide.mp4` + `tall.mp4` render + strict QA v2.8 + rendered visual eye-check).
   - **Next session action:** Poll `#374` (`id > 7868910061`), verify Step AH129 prints `QA_VERDICT PASS (0 failures)` + `visible_pct == 100.0%` / `dropout_count == 0` + eye-check pass on `c4` far serve & tennis-ball fireball size, update `ROADMAP.md` with exact numbers, and invite the owner to watch `~/kicksmash-local/unseen-7788/v9/{wide,tall}.mp4`.
2. **This handoff update PR (`docs-handoff-v2`):** Updating `docs/HANDOFF.md` with all 5 owner-requested sections and `[VERIFIED]`/`[BELIEVED]` tags.

### 4.2 Open Questions & Upcoming Owner Decisions
1. **Visual sign-off on Step AH129 `v9` reels (`unseen-7788`):** Once Mac finishes Step AH129, does the true tennis-ball-sized continuous fireball (including `0.72` soft strength during `sim_blind` bridges) and the `c4` far-baseline serve framing meet the owner's A+/v8 visual bar? *(Open — awaits Step AH129 render + owner watch.)*
2. **Next 2–3 unseen 4K matches for `>=95%` first-run generalization proof:** Which brand-new 90-minute 4K matches should run next on the Mac with **zero parameter changes**? Ideally include at least one **tripod-behind-glass** match (to verify near-corner serve FOV and `REPLAY_TRAIL=1` on a real winning slow-mo replay). *(Open — needs owner to confirm match files.)*
3. **Far-court player tracking (`far: []` in `tracks/*.json`):** Should we fix far-player persistence in `track.py`/`who.py` immediately after AH129 (before unseen match #2) so far servers/hitters get individual tracking instead of baseline-box fallback? *(Recommendation: Yes — high leverage for all unseen matches; `[BELIEVED]` to fix individual far-serve centering and far-hitter 3D strike accuracy.)*
4. **External web-app items waiting on owner (`ROADMAP.md` lines 3128–3152):**
   - Set `ANTHROPIC_WORKSPACE_ID` in Vercel + redeploy (unblocks 41 failed listening items & screenshot reader).
   - Send 1 test email to `book@` (proves Resend inbound routing).
   - Decide whether to rebuild owner's face template in `/vol/gallery/faces.json`.
   - Decide on any of the 4 unbuilt booked-court paste doors (Web Share Target, `.ics` upload, free-court slot check, `/booked` in group).
5. **Modal production promotion & Option S1 slow-mo:** Only after Mac proves `>=95%` first-run reliability across unseen matches, ask owner approval to deploy the `v9` pipeline to Modal `fastreel.py` and begin roadmap item Option S1 (inline `0.5x` mid-rally slow-mo).

---

## 5. Complete Index of All Markdown Files in the Repository (25 Files, `[VERIFIED]`)

| File | Lines | Purpose |
|---|---:|---|
| [CLAUDE.md](../CLAUDE.md) | 77 | Owner's 12 standing orders & core verification habit (auto-loaded by Claude Code). |
| [AGENTS.md](../AGENTS.md) | 255 | Cross-agent manual (auto-loaded by Antigravity): standing orders summary, `#374` synergy, commands, code map, 12 review rules. |
| [docs/HANDOFF.md](./HANDOFF.md) | (this file) | Self-contained handoff: current state, best reels, exact commands, known broken/failed, dated decisions, `[VERIFIED]`/`[BELIEVED]` tags, open items. |
| [ROADMAP.md](../ROADMAP.md) | 3,225 | Complete living roadmap: Built, Next, full `v1–v9` reel log (Steps A–Z, AA–AG, AH1–AH129), Open/Small, Deliberately Not, Parked. |
| [README.md](../README.md) | 238 | Public overview, setup, and auto-generated env var table (`node scripts/gen-docs.mjs`). |
| [docs/VISION.md](./VISION.md) | 79 | Stakeholder priority vision (Coaches -> Players -> Organisers -> Clubs), data model, channels, north star. |
| [docs/DECIDING.md](./DECIDING.md) | 459 | The 39+ numbered product/UX decision rules (yardstick for every feature request). |
| [docs/DESIGN.md](./DESIGN.md) | 177 | Mobile-first UI craft rules ("the iPhone standard", 390px budget, above-the-fold limits). |
| [docs/JOURNEYS.md](./JOURNEYS.md) | 174 | Five end-to-end stakeholder onboarding walks for UX audits. |
| [docs/OPERATING.md](./OPERATING.md) | 1,266 | Zero-staff ops runbook: ceilings, 60-day backups, secret placement, 100-player security plan, `/api/admin/*`. |
| [docs/DEPLOY.md](./DEPLOY.md) | 138 | Vercel, Supabase, and bot deployment guide. |
| [docs/MIGRATIONS.md](./MIGRATIONS.md) | 175 | Additive Drizzle migration workflow, `GRANT` + RLS rules, GitHub Actions Migrate workflow (IPv4 session pooler). |
| [docs/research/padel-video-analysis.md](./research/padel-video-analysis.md) | 129 | Foundational research: why sound, serve, and padel rules carry highlight extraction. |
| [docs/launch/directories.md](./launch/directories.md) | 64 | Copy-paste submission texts for AI assistant / MCP directories. |
| [CONTRIBUTING.md](../CONTRIBUTING.md) | 68 | Contributor setup and PR expectations. |
| [SECURITY.md](../SECURITY.md) | 34 | Security disclosure policy. |
| [.claude/skills/ship/SKILL.md](../.claude/skills/ship/SKILL.md) | 1,629 | Branch-to-merge checklist + full catalog of painful engineering mistakes already paid for. |
| [.claude/skills/note-desk/SKILL.md](../.claude/skills/note-desk/SKILL.md) | — | Feedback desk triage, shipping, and player thank-you workflow. |
| [.claude/skills/social-post/SKILL.md](../.claude/skills/social-post/SKILL.md) | — | Review and publish workflow for `@kicksma.sh` official social APIs. |
| [skills/kicksmash/SKILL.md](../skills/kicksmash/SKILL.md) | 61 | Public skill teaching external AI assistants to call Kicksmash's API/MCP. |
| [scripts/highlights/README.md](../scripts/highlights/README.md) | 1,116 | Technical manual for Python highlight scripts, models, timings, and `modal/fastreel.py`. |
| [scripts/bench/README.md](../scripts/bench/README.md) | 30 | Roteo vs Anthropic API latency/TTFT benchmark harness. |
| [packages/americano/README.md](../packages/americano/README.md) | 58 | Standalone `@erikv69/americano` pairing package. |
| [packages/levels/README.md](../packages/levels/README.md) | 46 | Standalone `@erikv69/levels` rating package. |
| [e2e/fixtures/README.md](../e2e/fixtures/README.md) & [tests/fixtures/client-messages/README.md](../tests/fixtures/client-messages/README.md) | 21 | Test fixture docs. |

---

## 6. Roadmap Summary (`ROADMAP.md` & `docs/VISION.md`, `[VERIFIED]`)

- **Built & Live:** One-link match-up (`kicksma.sh/{code}`), Telegram & Discord quiet single-card bots, crew Telegram groups, LINE/WhatsApp 1:1 adapters (awaiting accounts), autonomous Coach Book (6-tap setup, packages, waitlists, PromptPay/bank slips), Social & Serious Multi-Category Tournaments, 67 Thailand/Singapore clubs, demand signals (`/want`), passkeys, React 19 hydration `asyncJsxInsideHost` AST guard, PDPA `/privacy` & `/terms`, `/film` + `match_reels` + `match_stats` + Modal reel store (`serve.py`). `[VERIFIED]`
- **Next in Order:** (1) Finish & visually verify Step AH129 (`v9` continuous tennis-ball fireball + `c4` far-serve fix + QA v2.8); (2) Fix `far: []` far-court player tracking; (3) Prove `>=95%` first-run reliability with zero tuning on 2–3 brand-new unseen 4K matches locally on Mac (including tripod-behind-glass + winning slow-mo replays for `REPLAY_TRAIL=1`); (4) Promote proven `v9` to Modal production; (5) Build Option S1 inline slow-mo; (6) Public `@kicksma.sh` social publishing. `[VERIFIED plan; >=95% outcome BELIEVED pending unseen runs]`
- **Deliberately Not:** No accounts/passwords, no payments/commissions, no paid tiers while free tiers hold, no loud bots, nothing closed. `[VERIFIED]`
- **Parked:** WhatsApp Channels, Twilio/SMS, direct court-booking checkouts, no-show reliability rankings. `[VERIFIED]`

---

## 7. Chronological Reel Attempt History (`v1` -> `v9`, `[VERIFIED]`)

1. **`v1–v4` (13 Nov – 10 Dec):** Sound-first rally finder, YOLOX+RTMPose+DINOv2 ID, HDR tonemapping, 4K minimum rule, Option A/2C two-pass score engine (`honest.py`), Epidemic Sound API integration, Modal fastreel.
2. **Mac Lab Pivot + `v5–v6` (`m6s1`, Steps AC–AG, 11–14 Dec):** Moved all testing to Erik's Mac (`>=10 GB` free). `v5` caught 7 owner defects (fake pose slow-mos, bad zoom, team-only stats, redundant `share.mp4`). `v6` fixed slow-mos/logo/`share.mp4`, surfaced pan drift & per-player best-of stats.
3. **Unseen 85.1-Min 4K Match `IMG_7788.MOV` — `v7, v8a, v8b` (Steps AH1–AH33, 14–15 Dec):** Blind multi-set DP breakthrough (`$18.30 / $20.00` total API, `9/9` Set 1 exact, `6` stretches). `v8b` owner review caught 5 defects (dizzy pan, soft faces, early Clip 2, wrong-partner replay, dull short clip) -> `portrait_film.py`, cinema pan, Option 1 best rallies `>=10 s`.
4. **`v8c, v8d, v8e` (Steps AH34–AH67, 15–16 Dec):** `v8c` passed 7/7 internal checklist. `v8d` borderless A/B proved Option B (`TALL_FILL=blur`) beat full-bleed `608` (`89.8%` vs `79.5%`). `v8e` added center-tracking pan & `effective_net_y` (`6/6` serves) — owner watch still caught 9 defects -> mandate for automated QA before owner viewing.
5. **`v8f` & 1st `v9` (Steps AH68–AH87, 17–18 Dec):** Added `reel_qa.py` v1, `exposure.py` graduated ND, 2-view TrackNetV1 (`53.45%` cov), `ball_3d.py` (`81.0 km/h` fastest hit), `select_v8f_replays` (`0` bad replays). Owner watch exposed circular QA v1 blind spots (dizzy pan, cut-off servers, truncated `c5`).
6. **6-Rule `920 px` Overhaul & Smooth ADMM Pan (Steps AH88–AH105, 18–19 Dec):** Widened crop `810 -> 920 px`, funnel taut-string + `_ease_pan` ADMM QP, `c5` stretch `+3.8 s`, Option A honest sets-only, QA v2.1–v2.2 -> OpenCV 4739f verified `0` jolts / `0` twitches on AH105 `v9/tall.mp4`.
7. **Continuous 3D Fireball + WASB-HRNet + QA v2.3–v2.8 (Steps AH106–AH129, 19 Dec):**
   - AH106–AH108: Disabled false-locking classical 4K refiner; capped simulated apex `<=6.2 m`.
   - AH109–AH125: Added official WASB-HRNet + TrackNetV1 2-view native-4K ensemble -> **72-frame native-4K eye audit PASSED (`94%` real on-ball, `89%` tight, `89%` `sim_confident`)** and `PREFLIGHT_VERDICT PASS (0 issues)`.
   - AH126–AH127: Fixed WASB cache overwrite, music auto-discovery, `render.py` serve parity, `ball_near <= 150 px`; Mac honestly stopped at `c5 7/8=87.5%`.
   - AH128: Owner watch + Mac 4-min diagnostic caught `c3` sensor FOV limit, `c4` wrong-team receiver framing (`far: []`), and `106` `sim_blind` fireball dropouts + oversized flame.
   - **AH129 (`7d57e03`, PR #670, in flight on Mac now):** Option 1 continuous `6.54 cm` tennis-ball-sized fireball (`0` dropouts), `SIM_VERSION=13` audio-hit bridges, untracked far-baseline framing `[640, 1280]`, and non-circular QA v2.8.

---

## 8. Master Lessons Learned (`[VERIFIED]` — Do Not Repeat!)

1. **Never write circular QA.** Planner and QA must never share the same blind heuristic (`_select_server_record` vs `check_server_framing`, or TrackNet-only pan evaluation). Always cross-check against independent ground truth (team membership, audio-hit strikers, rendered `fire_trail_3d`, OpenCV pixel motion).
2. **Test what the renderer actually draws.** `100%` 3D arc continuity hid `106` rendered fireball dropouts because `fire_trail_3d` returned `[]` on `sim_blind`. QA v2.8 now calls `fire_trail_3d` directly at 30 fps.
3. **Never skip native-4K eye checks on real frames.** Metrics alone missed classical 4K false locks, roof arcs, oversized flames, and wrong-team receivers.
4. **Guard stronger neural caches unconditionally (`startswith('wasb_')`)** so weaker models never overwrite them.
5. **Scale overlays from real 3D physics (`focal_px * 0.0327 / dist_m`),** never arbitrary constants.
6. **Respect physical camera limits** (back-glass FOV misses near-corner servers; low-angle backlight caps far-court game proof) and test on tripod-behind-glass footage too.
7. **Eliminate discrete integer cliffs** (`n=8` `7/8=87.5% < 88%`) consistently in both planner and QA.
8. **Keep CI Python tests `python3 -I` pure-stdlib safe and 100% hermetic** (search local `work_dir` before `~/kicksmash-local/`).
9. **Web/DB/Infra (`.claude/skills/ship/SKILL.md`):** Check real outputs (`.next/server/**/*.nft.json`, `EXIT=` lines, live SQL, screenshots), additive Drizzle migrations only with `GRANT`+RLS via GitHub Actions IPv4 session pooler, await async Server Components before host JSX (`asyncJsxInsideHost`), prove every new guard by breaking the code first, keep VM `#374` watcher loops `<=480 s` with numeric `LID` guards and paginated counts.

---

## 9. Highlights Pipeline File Map (`scripts/highlights/`, `[VERIFIED]`)

| File | Role | Unit Test |
|---|---|---|
| `local_finish.py` | Mac local runner (`--v9 --strict`), local-first music discovery, `PRE_RENDER_PREFLIGHT`, render + QA | `test_local_finish.py` (31) |
| `ball_wasb.py` | 2-view native-4K WASB-HRNet (MPS) + TrackNetV1 ensemble | `test_ball_wasb.py` (26) |
| `ball_tracknet.py` | 2-view 4K TrackNetV1 + Viterbi DP linker (preserves `wasb_*` cache) | `test_ball_tracknet.py` (89) |
| `ball_3d.py` | Monocular 3D physics solver (`SIM_VERSION=13`), audio-hit multi-leg bridges | `test_ball_3d.py` (62) |
| `fireball.py` | Option 1 continuous `6.54 cm` tennis-ball-sized 3D fireball (`fire_trail_3d`, `draw_fireball`) | `test_fireball.py` (30) |
| `tallfollow.py` | `920 px` corridor taut-string + ADMM smooth ease panner + far-baseline untracked serve framing | `test_tallfollow.py` (104) |
| `reel_qa.py` | Non-circular QA v2.8 (`--preflight` + `--strict`): pan, smoothness, hitter, server/far-baseline, rendered fireball dropouts, exposure, audio | `test_reel_qa.py` (77) |
| `render.py` | FFmpeg wide & tall compositor (`FIRE_BALL=1`, `REPLAY_TRAIL=1`, graduated ND, `bt709`) | `test_exposure.py` (22) |
| `score_bridge.py` | Score engine -> `points.json`, best-of stats card, dead/active tail sync, honest score boxes | `test_score_bridge.py` (595) |
| `fast_points.py`, `exposure.py`, `portrait_film.py`, `versus.py` | Audio hits/`effective_net_y`, glare ND, whole-film 4K portraits, intro VS cards | `test_fast_points.py`, `test_exposure.py`, `test_portrait_film.py` |
