# Kicksmash Session Handoff — Complete Project, Roadmap, Docs, Reel History & Lessons Learned

**Snapshot time:** 19 December 2026, 21:38 Thailand time (UTC+7)
**Repository:** `evhg/padel-matchup` (`main` at `7d57e03`, PR #670 merged and green)
**Primary active coordination thread:** GitHub issue `#374` (latest cloud command: Step AH129, comment `7868910061`, posted 21:36 Thailand time)
**Privacy rule (`AGENTS.md` rule 5):** Never write player names, club names, secrets, images, or video into git commits, pull requests, docs, or `#374` comments. Use match IDs (`m6s1`, `unseen-7788`), clip IDs (`c0..c5`), and player track IDs (`P0..P3`).

---

## 1. Quick-Start Resume Checklist (First 60 Seconds of Any New Session)

1. **Sync git first:**
   ```bash
   git checkout main && git pull --ff-only origin main
   ```
2. **Read the latest `#374` comments** (always paginate — `#374` has >585 comments):
   ```bash
   gh api --paginate /repos/evhg/padel-matchup/issues/374/comments \
     --jq '.[] | "\(.id) \(.created_at) \(.body | split("\n")[0])"' | tail -n 10
   ```
3. **Check what is in flight right now (Step AH129):**
   - Step AH129 (`#374` comment `7868910061`, posted 21:36 Thailand time on commit `7d57e03`) instructs the Mac lab to:
     - **Step A (~15 s):** Pull `7d57e03`, confirm `df -h ~ >= 10 GB`, run all 10 highlight Python test suites hermetically (no `HOME` override).
     - **Step B (~45 s):** Refresh `ball3d/` (`SIM_VERSION=13` audio-hit-anchored multi-leg bridges from cached WASB `ball4k/`), run `FIRE_BALL=1 reel_qa.py --preflight --v9 --strict`, confirm `PREFLIGHT_VERDICT PASS (0 issues)`, `visible_pct == 100.0%` / `dropout_count == 0` across `c0..c5`, and `c4` serve framing `VX` in `[360, 640]` (`untracked_far_baseline`).
     - **Step C (~25–30 min, only if Step B passes):** Render `wide.mp4` + `tall.mp4` with `FIRE_BALL=1 REPLAY_TRAIL=1 local_finish.py --work "$WORK" --layouts wide,tall --v9 --strict --reuse-existing`, verify `QA_VERDICT PASS (0 failures)`, `ffprobe` (`bt709 x3`), and **visual eye-check** on rendered `wide.mp4` and `tall.mp4` (especially `c4` far serve at `~01:40`, `c3` right-edge pin at `~01:17`, tennis-ball-sized continuous fireball across `c0..c5`, `c5` pan/ending, `stats_card`, and outro).
   - Mac polls `#374` every ~15 minutes. If Step AH129 passes, update `ROADMAP.md` with the exact measured AH129 numbers and report to the owner for visual watch & sign-off.
4. **Before changing any web/API/DB code:** Read `AGENTS.md`, `CLAUDE.md`, `docs/DECIDING.md`, and `.claude/skills/ship/SKILL.md`. Run `GATE_E2E=auto bash scripts/gate.sh` before pushing.

---

## 2. Standing Orders & Non-Negotiable Owner Rules

### Twelve Standing Orders (`CLAUDE.md` & `AGENTS.md` rule 1)
1. **Wall clock first, credits second.** What wastes time is rework. Batch independent reads/checks; run fast preflight before long renders; use auto-merge on green PRs.
2. **Every change improves scalability or leaves it alone** (`AGENTS.md` rule 12).
3. **One-shot autonomy.** Decide routine items and state assumptions. Stop ONLY for owner decisions: schema migrations, identity/personal data, behaviour people rely on, outward-facing actions (emails/posts/PR merges), and payments.
4. **Simplified Technical English (ASD-STE100) + Thailand time (`Asia/Bangkok`, UTC+7) to the owner.** Active voice, simple tenses, short sentences (instructions <=20 words, descriptions <=25 words, <=6 sentences per paragraph), no internal shorthand or UTC times.
5. **Thank every player whose feedback note ships** and add a `/built` line (`publicSummary`, plus `publicImage` in `public/built/` when visible).
6. **Read production via `/api/admin/sql`, never via Supabase MCP** (batch questions in one SQL query).
7. **Frame every owner question as a decision:** named options, pros/cons, clear recommendation. Never ask about facts; report facts.
8. **No unsolicited privacy steps** (owner, 23 Nov 2026: hobby game among friends; stats and rankings on by default with opt-out; never add consent/opt-in walls unless explicitly requested).
9. **Compliance never worsens UI/UX.** Put legal text in `/privacy`, defaults, or behind a fold.
10. **A+ / v8 bar only.** A reel below the v8 standard is NOT shown even to players. A reel meeting the v8 standard may go public (Instagram, TikTok, site) with match sound.
11. **Official social APIs only (`@kicksma.sh`).** Active agent reviews each post; daily summary to the owner.
12. **Full 4K pixels (3840x2160, 60 fps, unshrunk crops) are the minimum for ball/line calls** (owner, 29–30 Nov 2026). No step uses 1080p unless proven as reliable as 4K.

### Hardware, Budget & Multi-Agent Synergy Rules (`AGENTS.md` rules 2–6)
- **Git is the only shared memory.** Never rely on one agent platform's chat memory. Record every decision, measured result, and open item in `ROADMAP.md`, `docs/DECIDING.md`, `docs/HANDOFF.md`, `AGENTS.md`, or `.claude/skills/ship/SKILL.md`.
- **Mac for ALL testing, experiments, debugging, prototype renders, and fine-tuning; Modal for production ONLY** (owner, 11 Dec 2026).
  - ZERO `modal run` and ZERO `modal deploy` during development/testing.
  - `modal volume get` to copy store files to the Mac is allowed.
  - A standard moves to Modal ONLY after it is proven locally on the Mac and meets every criterion.
- **Mac disk floor:** Keep **>= 10 GB free** on Mac disk at all times (currently ~100 GiB free). Never delete backup folders unless the owner asks.
- **No paid API spend without owner approval** (and check Mac local options first; `$0` local runs are always preferred).
- **Clear lanes:** Local Mac runs `scripts/highlights/**` builds, 4K eye checks, and real-footage validation; Cloud writes/merges code, CI, PRs, and docs (`ROADMAP.md`, `docs/HANDOFF.md`). Only the owner merges/approves (squash auto-merge with branch protection handles CI-green merges).
- **CI scopes (`scripts/ci-scope.mjs`):** Highlight/docs-only PRs (`scripts/highlights/**`, `docs/**`, `ROADMAP.md`, `AGENTS.md`, `CLAUDE.md`) run the fast ~1 min CI suite; web/DB PRs and every push to `main` run the full PGlite + real Postgres + Playwright E2E suite.
- **No model identifiers** as team, role, or lane labels in docs, issue comments, or PR titles (code may name the models it calls).

### Locked-In Owner Reel Decisions (Dec 2026)
| Date | Topic | Owner Decision |
|---|---|---|
| 11 Dec 2026 | Compute & disk | Mac for all testing/fine-tuning, Modal for production only; keep `>= 10 GB` free on Mac disk. |
| 14 Dec 2026 | Stats card | **Best-of stats only**, individual player stats (not team averages); every player ideally named at least once; remove meaningless stats like "Longest rally served". |
| 14 Dec 2026 | Share file | Do not build `share.mp4` by default (almost identical size to `tall.mp4`); keep opt-in (`--make-share`). |
| 15 Dec 2026 | Rally selection | **Option 1:** Select the match's best rallies (`>= 10 s`) across all sets; show live game/point score on mathematically proven games and honest sets-only (`0-0` / `1-0`) on unproven games. |
| 16 Dec 2026 | Tall framing | **Option B (`TALL_FILL=blur`, darkened blurred ambient bands, upgraded to `TALL_VIEW=920` on 18 Dec)** for fixed back-glass phone mounts; full-bleed `608` only when a tripod sits several meters behind the court. |
| 16 Dec 2026 | Slow-motion style | **Option S2** (post-clip 4K 2x slow-mo replays) ships now; **Option S1** (inline `0.5x` mid-rally speed-ramp slow-mo with slowed real court audio) goes on the roadmap for after the baseline is signed off. |
| 18 Dec 2026 | Unproven games | **Option A:** Low-angle backlit footage prevents proving every game score; QA fails only if a mathematically proven game (`GAME_SURE = 2.94`) is dropped, and accepts honest sets-only boxes when games are unproven. |
| 19 Dec 2026 | WASB weights | Approved downloading official Apache 2.0 `wasb_tennis.pth.tar` (SHA-256 pinned) to `~/kicksmash-local/models/`. |
| 19 Dec 2026 | Fireball behavior & size | **Option 1 + tennis-ball size:** 100% continuous fireball across the whole rally (`serve_t` to `dead_t`, zero on/off blinking) using player/audio-anchored 3D physics across blind gaps (softer flame strength on long simulated gaps), **at the exact apparent size of a real tennis/padel ball (`6.54 cm` diameter)**. |

---

## 3. Complete Index of All Markdown Files in the Repository (25 Files)

| File | Lines | Purpose & When to Read |
|---|---:|---|
| [CLAUDE.md](../CLAUDE.md) | 77 | Owner's 12 standing orders and core engineering habit ("check what the thing does, not what its description says"). Auto-loaded by Claude Code. |
| [AGENTS.md](../AGENTS.md) | 255 | Cross-agent working manual (auto-loaded by Antigravity): standing orders summary, multi-agent `#374` workflow, commands, code map, 12 review rules, and feature/channel recipes. |
| [README.md](../README.md) | 238 | Public project overview, features, architecture, local setup, and auto-generated env var table (`node scripts/gen-docs.mjs`). |
| [ROADMAP.md](../ROADMAP.md) | 3,188 | Full living product & engineering roadmap: Built, Next in order, complete highlight reel development log (`v1–v9`, Steps A–Z, AA–AG, AH1–AH129), Open/Small items, Deliberately Not, and Parked. |
| [docs/HANDOFF.md](./HANDOFF.md) | (this file) | Single self-contained session handoff combining live state, all docs, roadmap summary, complete reel history (`v1–v9`), and master lessons learned. |
| [docs/VISION.md](./VISION.md) | 79 | Product vision ordered by stakeholder priority (1. Coaches, 2. Players, 3. Tournament organisers, 4. Club operators), data strategy, channels, and north star (`matches played per week`). |
| [docs/DECIDING.md](./DECIDING.md) | 459 | The 39+ numbered product & UX decision rules (one job per screen, quiet bots, coach book, tournaments, groups, notices, passkeys, reels). Yardstick for every feature request. |
| [docs/DESIGN.md](./DESIGN.md) | 177 | Visual & UI craft rules ("the iPhone standard": mobile-first 390px budget, typography, colour, spacing, above-the-fold limits). |
| [docs/JOURNEYS.md](./JOURNEYS.md) | 174 | Five end-to-end stakeholder onboarding walks (coach, player, organiser, club operator, newcomer) used as UX audits. |
| [docs/OPERATING.md](./OPERATING.md) | 1,266 | Zero-staff production operations runbook: service ceilings, backups (60-day rolling), secret placement, security plan at 100 real players, daily checks, and `/api/admin/*` doors. |
| [docs/DEPLOY.md](./DEPLOY.md) | 138 | Deployment guide for Vercel, Supabase, bots, and env configuration. |
| [docs/MIGRATIONS.md](./MIGRATIONS.md) | 175 | Additive database migration workflow (`pnpm db:generate`, `GRANT` + RLS in every migration, GitHub Actions Migrate workflow, session pooler IPv4 lesson). |
| [docs/research/padel-video-analysis.md](./research/padel-video-analysis.md) | 129 | Original research on padel video analysis: why sound + serve + rules carry the highlight reel. |
| [docs/launch/directories.md](./launch/directories.md) | 64 | Ready-to-paste texts for submitting Kicksmash to AI assistant / MCP directories. |
| [CONTRIBUTING.md](../CONTRIBUTING.md) | 68 | External contributor setup, PR expectations, and test commands. |
| [SECURITY.md](../SECURITY.md) | 34 | Security disclosure policy and scope. |
| [.claude/skills/ship/SKILL.md](../.claude/skills/ship/SKILL.md) | 1,629 | Branch-to-merge shipping checklist AND the complete chronicle of painful mistakes this project already paid to learn (must-read before any web/DB PR). |
| [.claude/skills/note-desk/SKILL.md](../.claude/skills/note-desk/SKILL.md) | — | Workflow for reading, triaging, shipping, and thanking players for feedback notes (`/api/admin/feedback`). |
| [.claude/skills/social-post/SKILL.md](../.claude/skills/social-post/SKILL.md) | — | Workflow for reviewing and publishing A+ content to `@kicksma.sh` via official APIs. |
| [skills/kicksmash/SKILL.md](../skills/kicksmash/SKILL.md) | 61 | Public agent skill teaching external AI assistants how to call Kicksmash's open API / MCP server. |
| [scripts/highlights/README.md](../scripts/highlights/README.md) | 1,116 | Full technical manual for the Python highlight reel pipeline, models, timings, `modal/fastreel.py`, and early pipeline lessons. |
| [scripts/bench/README.md](../scripts/bench/README.md) | 30 | Benchmark harness comparing Roteo vs Anthropic API latency, TTFT, and reliability. |
| [packages/americano/README.md](../packages/americano/README.md) | 58 | Standalone open-source `@erikv69/americano` rotation/pairing package. |
| [packages/levels/README.md](../packages/levels/README.md) | 46 | Standalone open-source `@erikv69/levels` 0–7 Elo-style padel rating package. |
| [e2e/fixtures/README.md](../e2e/fixtures/README.md) & [tests/fixtures/client-messages/README.md](../tests/fixtures/client-messages/README.md) | 21 | Fixture docs for Playwright E2E and client-messages i18n guard tests. |
| [.github/ISSUE_TEMPLATE/](../.github/ISSUE_TEMPLATE/) (`bug_report.md`, `feature_request.md`) | — | GitHub issue templates. |

---

## 4. Product & Engineering Roadmap Summary (`ROADMAP.md` & `docs/VISION.md`)

### North Star & Stakeholder Priority
- **North star:** **Matches played per week**, across every channel and city.
- **Stakeholder priority (earlier wins conflicts):** 1. Coaches -> 2. Players -> 3. Tournament organisers -> 4. Club operators.

### Built & Live (Web App, Channels, Data)
- **One-link match-up** (`kicksma.sh/{code}`): no accounts/passwords, atomic joins, waitlists, reserved holds, lineup fixes within 7 days, `.ics` calendars, passkeys, 3 locales (`en`/`ru`/`es`).
- **Channels:** Telegram & Discord bots (quiet single-card edit-in-place, crew Telegram groups, free-court `times?`, weekly best times), LINE bot built (awaits Official Account), WhatsApp 1:1 built (awaits Meta OBA).
- **Coach book:** 6-tap setup, autonomous student booking/rescheduling/cancellation, packages, waitlists, PromptPay & bank-slip payment notes, helper managers.
- **Tournaments:** Social nights (Americano, Mexicano, King of the Court, rotating or fixed pairs) + full multi-category serious competitions (group stage, knockout, consolation, qualifying, court scheduling, live scores, repeating Open series).
- **Clubs & Demand:** 67 listed clubs in Thailand & Singapore, club pages, weekly programmes, coach activity view, player demand signals (`/want`), venue rankings, match stats (`match_stats`), and match reel hosting/upload (`match_reels`, `/film`, Modal store `serve.py`).
- **Stability & Security:** React 19 Flight/hydration `asyncJsxInsideHost` AST guard app-wide (`0/18` hydration errors), automated Drizzle migrations + RLS checks, 60-day rolling backups, `/api/me/export` full export, PDPA `/privacy` & `/terms`.

### Active Priority: Highlights Reel Engine (`v8` / `v9` Standard)
1. **Finish Step AH129 on `unseen-7788` (`v9`)** — verify `QA_VERDICT PASS (0 failures)` under QA v2.8, rendered eye-check, and owner visual sign-off on continuous tennis-ball-sized fireball + `c4` far-serve fix.
2. **Fix far-court player tracking (`far: []` in `tracks/*.json`)** — Mac AH128 proved every `unseen-7788` track file had `far: []` (only near pair tracked), forcing far-serve fallback to the `[640, 1280]` baseline box instead of tracking the individual far server/hitters.
3. **Unseen-match generalization proof (target: >=95% first-run confidence):** Run the exact automated `v9` pipeline with **zero parameter tuning** on **2–3 brand-new unseen 4K matches** locally on Mac — including at least one elevated/tripod match with clear winning slow-mo replays to visually verify `REPLAY_TRAIL=1` (Approach B comet trail) and near-corner FOV.
4. **Promote proven `v9` standard to Modal production** (only after Mac proves first-run reliability across unseen matches, with owner approval).
5. **Roadmap item (owner, 16 Dec 2026):** Option S1 inline `0.5x` mid-rally slow-mo style (after `v9` baseline is signed off).
6. **Public social publishing (`@kicksma.sh`):** Official Instagram & TikTok APIs once A+/v8 reels are reliably shipping.

### Open, Small & Ready Items (`ROADMAP.md` lines 3089–3163)
1. **Security hardening at 100 real players** (currently ~21 real players): move production DB role from `postgres` to `kicksmash` (enforcing RLS), rotate `CRON_SECRET` / `RESEND_API_KEY` / `VERCEL_TOKEN`.
2. **Owner face-gallery template rebuild:** `/vol/gallery/faces.json` owner template matched another player at `0.615` (`0.256` on true track); rebuild cleanly when owner approves.
3. **Booked-court paste doors:** 4 unbuilt ideas awaiting owner decision (Web Share Target, `.ics` upload, free-court slot check, `/booked` in crew group).
4. **External config waiting on owner:** `book@` inbound mail test (Resend) and `ANTHROPIC_WORKSPACE_ID` in Vercel (required by workspace-unscoped Anthropic key since 14 Oct 2026).
5. **Decision B (Phuket 2nd organiser):** Count organisers with a match since 11 Oct 2026 and report.

### Deliberately Not & Parked
- **Deliberately not:** No accounts/passwords, no payments/commissions, no paid tiers while free tiers hold, no loud bots, nothing closed.
- **Parked:** WhatsApp Channels, Twilio/SMS, direct court-booking platform checkouts, player reliability/no-show rankings.

---

## 5. Complete History of All Reel Attempts, Failures & Successes (`v1` -> `v9`)

### Phase 1: Foundations & Early Automated Pipeline (`v1`–`v4`, 13 Nov – 10 Dec 2026)
- **What we built:** Sound-first rally finder (`audio.js` / `fast_points.py`, reading 40 GB 4K audio in ~25 s via `-map 0:a:0 -vn`), YOLOX + RTMPose + DINOv2 player identification (`ident.py`, `who.py`), HDR-to-SDR tonemapping (`hdr.py`), intro cards (`versus.py`, Kokoro TTS), stats cards (`movement.py`, `cards.py`), and `modal/fastreel.py`.
- **Key breakthroughs:**
  - Owner's 4K minimum rule (29–30 Nov 2026): downscaled 1080p/proxy frames cannot make reliable line/ball calls -> unshrunk native 4K crops mandatory.
  - Two-pass Option A / Option 2C score engine (`score_engine.py`, `pass1_score.py`, `score_bridge.py`, `escalate.py`): combines deterministic serve/side/rotation DP with targeted 4K vision reads only on ambiguous decider points, plus `honest.py` mathematical certainty tiers (`GAME_SURE = 2.94`) so a reel never displays guessed scores.
  - Epidemic Sound live integration (`epidemic.py`, soundtrack synced to drop after intro; fixed 3 live API schema mismatches).
- **Failures & pivots:**
  - Roteo `api.roteo.ai` 4 MB body limit caused 43/44 HTTP 413 errors until switched to `media.roteo.ai` (32 MB).
  - Running rapid prototype iterations on Modal wasted wall clock and credits -> **Owner Decision (11 Dec 2026): move ALL testing, debugging, and fine-tuning to Erik's Mac; reserve Modal strictly for production.**

### Phase 2: Local Mac Lab `v5` & `v6` on Known 4 Dec Match (`m6s1`, Steps AC–AG, 11–14 Dec 2026)
- **`v5` attempt (`~/kicksmash-local/m6s1-v5/`, `185.95 s`):**
  - *What improved:* Unclipped intro cards (`NO_SCORE_SPOILER=1`), Epidemic soundtrack, animated stats card, local Mac finish runner (`local_finish.py`).
  - *Owner watch — 7 failures caught:*
    1. Slow-mo 1 showed a player walking forward (pose reaction, not a shot).
    2. Slow-mo 2 showed a player looking around.
    3. Logo placement should be top-left.
    4. Slow-mo 3 showed a player bending over to pick up a ball; next slow-mo had ball almost off-screen.
    5. Around `02:30` camera zoomed on right-side player while ball was played near-left.
    6. Stats card named only one pair (missing individual/serve-win/fastest-hit stats).
    7. `share.mp4` was nearly the same size as `tall.mp4` (redundant).
- **`v6` attempt (`~/kicksmash-local/m6s1-v6/`, `157.46 s`):**
  - *What improved:* Disabled pose-reaction slow-mos (`0` fake reactions, `4` real shot replays), moved logo top-left, made `share.mp4` opt-in, fixed `tallfollow.py` far-court drift (`112–134 s`).
  - *Owner watch feedback:* Tall camera panning still lost the ball and lingered on idle players; stats should be per-player ("best-of stats only"), ideally naming every player at least once.

### Phase 3: Unseen 85.1-Min 4K Match (`IMG_7788.MOV`) — `v7`, `v8a`, `v8b` (Steps AH1–AH33, 14–15 Dec 2026)
- **Goal:** Prove end-to-end generalization on a brand-new, unseen 85.1-min 4K match (`IMG_7788.MOV`, score `6-3 4-5`, low-angle back-glass mount with strong sunlit far-court glare).
- **Score-engine breakthrough (`AH12–AH29b`, `$18.30 / $20.00` total API spend):**
  - Solved blind multi-set DP with drinks-break guards (`>= 90 s` gap penalty), end-swap locks, and targeted 4K reads -> `9/9` Set 1 games exact + `6` clean multi-set stretches on 100% blind split.
- **`v8b` attempt (`~/kicksmash-local/unseen-7788/v8b/`, `137.7 s`):**
  - *Owner watch — 5 failures caught:*
    1. Erratic dizzy tall pan (`13–14` reversals, `1,429–1,670 px/s`, pre-serve `±127 px` swings).
    2. Soft/upscaled intro portraits (looking down) -> built `portrait_film.py` scanning all 85 min for sharp upright 4K close-ups.
    3. Clip 2 started `4.2 s` early (pre-serve chatter) -> added `ball_verified_serve` anchoring.
    4. Clip 2 replay framed wrong partner (`ball_hit_player` added).
    5. Included a dull `6.8 s` routine point -> owner chose **Option 1** (best rallies `>= 10 s` across all sets, honest sets-only box on unproven games).
    6. Also caught on wide/tall review: soundtrack started before team announcement; black top/bottom bands too thick; marathon rally merged two points; wide lacked community end card; `Longest rally served` was meaningless.

### Phase 4: `v8c`, `v8d`, `v8e` — Framing A/B, Center-Tracking Pan & 9-Defect Wake-Up (Steps AH34–AH67, 15–16 Dec 2026)
- **`v8c` (`157.1 s`):** Passed 7/7 internal visual checklist (`4/4` sharp 4K portraits, `6/6` serves within `0.46 s`, cinema pan cut reversals `13 -> 2`, synced soundtrack, community end card on both layouts).
- **`v8d` (`173.17 s`):**
  - Ran borderless A/B test comparing `TALL_VIEW=810` ambient blur (`89.8%` ball-in-view) vs `TALL_VIEW=608` full-bleed (`79.5%`, ~2x more misses). Owner chose **Option B** (ambient blur for back-glass mounts) + **Option S2** (post-clip slow-mo, Option S1 to roadmap).
  - *Owner watch failure:* Edge-hugging taut-string panner frequently panned **opposite** to ball travel (`~28.5%` opposite-dir rate) and ignored active players during ~70% ball-detector NaN gaps.
- **`v8e` (`171.30 s`):**
  - Replaced panner with fused ball + player zero-phase center-tracking (`effective_net_y` fixed `6/6` serves; opposite-dir pan cut `28.5% -> <=9.3%`).
  - *Owner watch — 9 defects caught (critical turning point!):*
    - Ball off screen / camera panning away from action (`00:19`, `01:26`, `02:29`).
    - Slow-mo featured a non-special shot by the losing team (`00:51`).
    - Backlit sun glare washed out the yellow ball on the far court.
    - Server off screen (`01:23`), idle player framed at clip start (`01:50`), wrong player framed during return (`01:37`).
    - Abrupt ending (`02:41`).
  - **Owner mandate:** *"Why did you not pick these up before asking me to watch the reels? Make these tests part of every run so you don't have to wait for me to point them out."*

### Phase 5: `v8f` & First `v9` — TrackNetV1 + Automated QA v1 + First 3D Solver (Steps AH68–AH87, 17–18 Dec 2026)
- **What we built:**
  - `reel_qa.py` (automated 2-second `--preflight` + `--strict` post-render QA gate), `exposure.py` (graduated ND far-court glare suppression + yellow boost), `ball_tracknet.py` (2-view native-4K TrackNetV1 on MPS, lifting real coverage from `38.8%` classical -> `53.45%`), `ball_3d.py` (monocular 3D physics + `81.0 km/h` fastest hit + `REPLAY_TRAIL=1`), `select_v8f_replays` (strict winning-team finishing-shot gate -> `0` bad replays).
- **`v8f` & `v9` outputs (`154.09 s`, `QA_VERDICT PASS`):**
  - *Owner watch — STILL FAILED in real viewing!*
    - Erratic dizzy panning (`01:09`), overshoots (`00:52`, `01:03`, `01:22`), off-screen/half-cut-off servers (`00:28`, `01:18`), idle player start (`00:09`), last clip (`c5`) cut off mid-point, and medium rallies wrongly titled "Marathon rally".
  - **Why QA v1 missed all of them:** TrackNetV1 was blind on ~47% of rally frames and QA v1 simply **skipped blind frames** (circular TrackNet-only evaluation); QA v1 checked only `serve_t` point-in-crop (not full human box across follow-through); QA v1 had no smoothness/reversal/overshoot checks and checked clip end only against a stale `dead_t` that was already too early.

### Phase 6: 6-Rule Tall-Crop Overhaul (`920 px`), QA v2.1 & QA v2.2 ADMM Smooth Pan (Steps AH88–AH105, 18–19 Dec 2026)
- **Inspired by reference highlight reel analysis (6-rule overhaul):**
  1. Widened tall crop `810 -> 920 px` (`48%` of 4K court width; halves ambient bands and slashes needed panning).
  2. Exact O(n) funnel taut-string + monotone PCHIP corridor panner (`tallfollow.py`).
  3. Non-circular QA v2.1 (`reel_qa.py`): active hitter framed at every audio hit (`check_hitter_in_frame`), full server bounding-box check (`check_server_framing`), dizzy/overshoot pan gates (`check_pan_smoothness`), `stretch_end` mid-point cut guard (`check_midpoint_cut`, fixed `c5` by extending stretch `+3.8 s` to `4437.98 s`), honest titles & Option A sets-only score boxes, and `v9` 3D coverage lift over played rally window (`+5.13%`).
- **Step AH105 (QA v2.2 — C2 cinema smoothness):**
  - OpenCV phase correlation across all `4,739` frames of AH104 `v9/tall.mp4` revealed `31` dead-stop `>12 px/f` jolts, `138` 1-frame speed jumps `>8 px/f`, and `2` 4-frame twitches.
  - Built `_ease_pan` (box-constrained ADMM QP inside ball/server/hitter corridors) + QA v2.2 gates (`max_accel <= 2.5 px/f²`, `max_peak <= 16.5 px/f`, `0` 6-frame twitches).
  - Verified on `~/kicksmash-local/unseen-7788/v9/tall.mp4` (`110.9 MB`, `158.358 s`): speed jumps `138 -> 0`, dead-stop jolts `31 -> 0`, twitches `0`.

### Phase 7: Continuous 3D Physics Fireball, WASB-HRNet Ensemble & QA v2.3–v2.8 (Steps AH106–AH129, 19 Dec 2026)
- **Owner ask (19 Dec morning):** After watching the overnight `FIRE_BALL=1` re-render, the owner reported the fireball turned on/off, jumped around, and was off-ball. He asked for a 3D physics trajectory simulation overlaid with the actual flight path for continuous, accurate tracking.
- **Step-by-step progression (`AH106–AH129`, `$0` API spend, Mac only):**
  - **AH106–AH108 (`SIM_VERSION=2..3`, PR #650–#651):** Built continuous 3D ballistic simulation (`simulate_rally_3d`, exact `0.000 m` seams) and QA v2.3–v2.4. Mac's 72-frame native-4K visual audit exposed two root causes of off-ball flames: (a) the classical 4K refiner locked onto static background clutter/players, and (b) multi-second single arcs arced >8 m into the roof. Disabled classical refiner by default, capped simulated apex at `<= 6.2 m`, and added TrackNet raw neural tube rescue.
  - **AH109–AH115 (`SIM_VERSION=4..8`, PR #652–#658):** Integrated **WASB-HRNet (`wasb_tennis.pth.tar`, Apache 2.0, owner-approved)** in a 2-view native-4K ensemble with TrackNetV1 (`ball_wasb.py`, MPS accelerated). Fixed MPS device selection, 60 fps time-alignment (`+-3` frame calibration), residual-verified LM depth re-anchoring, `obs_uv` spin-lock preservation, fast sequential 4K motion veto on static suspect arcs, and QA v2.6 invariants (`sim_confident <= 175 km/h`, `obs_uv drift <= 12 px`).
  - **AH116–AH125 (`SIM_VERSION=9..12`, PR #659–#667):** Precision-first bridge calibration, perspective near-court blob cap (`300 px / y>=575`), and 920px `tallfollow` fixes (core hitter dead zone, flight-endpoint `b_med`, `_brake_opposite` safety cushion, `_ease_pan` edge-ball dwell).
    - **MAJOR MILESTONE — Step AH125 Step B (19:20 Thailand time):**
      - `PREFLIGHT_VERDICT PASS (0 issues)` across all 6 clips (`c0 99.6%/1f`, `c1–c4 100%/0f`, `c5 99.8%/1f`, `100%` 3D continuity, `0.000 m` seams).
      - **72-frame native-4K 3-frame-strip visual audit (every strip inspected by eye) PASSED:**
        - Real on-ball (`<= 55 px` 4K): **34/36 (94%)** (bar `>= 80%`)
        - Real tight (`<= 24 px` 4K): **32/36 (89%)** (bar `>= 60%`)
        - Real no-ball false locks: **2/36** (bar `<= 5/36`)
        - `sim_confident` (`<= 90 px` 4K): **32/36 (89%)** (bar `>= 65%`)
        - Combined accuracy: **66/72 (91.7%)**!
    - **AH125 Step C bugs caught by strict QA:** (1) `ball_tracknet.py` overwrote WASB `ball4k/` caches because it only checked `'neural' in src`, (2) `render.py` re-ran `filter_body_flights` on `ball3d` and used sustained wrist speed instead of `dw.max()` (breaking `c0` serve `VX=314`), (3) `--music-file` omitted -> `-47.3 dB` silent `stats_card`.
  - **AH126 (PR #668, `347e349`):** Fixed all 3 AH125 Step C bugs (`wasb_*` cache preservation, `render.py` parity, `discover_music_file()` auto-finding `~/kicksmash-local/kicksmash-music-bounce.mp3`, plus in-process `PRE_RENDER_PREFLIGHT`). Full render finished (`wide.mp4` 160.5 MB, `tall.mp4` 111.7 MB, `159.33 s`, `bt709 x3`, saved in `fire4-ah126-qafail/`). Passed serve, pan, audio, 3D, and `c0..c4` hitter 100%; failed ONLY on `c5 f=384` (which Mac's 4K eye check proved was a false `258 px` `ball_near` attribution to a walking non-striker `P3`).
  - **AH127 (PR #669, `67ad4df`):** Tightened `ball_near <= 150 px` and made `discover_music_file` local-first/hermetic. Mac stopped honestly at Step B because dropping `f=384` + 2 other hits brought `c5` to `7/8 = 87.5% < 88%` (a discrete integer rounding cliff at `n=8`).
  - **AH128 (Owner watch of `fire4-ah126-qafail/tall.mp4` + Mac read-only diagnostic, 21:21 Thailand time):**
    - Owner spotted **3 huge issues QA missed**, and Mac proved the exact root cause of every one in 4 minutes:
      1. **`c3` (`01:17`) server off screen:** Physically outside the 4K camera lens even in `wide.mp4` (back-glass mount FOV limit; only hand at `(1830, 1000)` visible); `tall.mp4` was already pinned at `VX=1000` (right edge limit).
      2. **`c4` (`01:40`) server off screen (REAL BUG):** `serving_team=0` was correct and the real server was the far-right player (`x ≈ 1020`, serving at `144.4–144.6`, `serve_t` `143.71` was `0.7 s` early). Every track file had `far: []`, so `c4` tracked only near receivers `P2, P3` (team 1). Because `team_cands` was empty, **both `tallfollow._select_server_record` and `reel_qa.check_server_framing` silently fell back to team 1**, centered on near receiver `P2` (`VX=928`), and circular QA graded that wrong-team receiver as 100% PASS!
      3. **Fireball turning on & off mid-rally (REAL BUG — 106 dropouts across 6 clips!):** Every single OFF window (`visible = 34.6–56.5%`, `47` flickers `<0.2 s`, `39` `0.2–1 s`, `20` `>=1 s`) came from `fire_trail_3d` returning `[]` on `sim_blind` arcs, while QA checked `continuity_pct` on `continuous_arcs` (`100%`) with a `28%` `confident_pct` floor and ZERO dropout check!
  - **AH129 (PR #670, `7d57e03` — IN FLIGHT ON MAC NOW, posted 21:36 Thailand time):**
    - Owner chose **Option 1 + true tennis-ball size**.
    - `fireball.py`: `fire_trail_3d` defaults to `allow_blind_sim=True` (0 mid-rally dropouts, smooth `0.72` strength on `sim_blind`); `depth_scale_3d(dist_m, focal_px)` + `draw_fireball` (`r_head=4.2*sc`, `glow_sig=3.2*sc`, `max_len=85*sc`) match true `6.54 cm` tennis-ball apparent size 1:1.
    - `ball_3d.py` (`SIM_VERSION=13`): `_bridge_multi_legs` anchors long blind-gap strike knots onto real `points.json` audio `hits_s` + tracked player 3D positions.
    - `tallfollow.py`: Never falls back to a receiving-team player on serve; untracked far-team serves (`c4`) frame the full far baseline `[640, 1280]` (`VX` in `[360, 640]`) through serve + follow-through.
    - `reel_qa.py` (QA v2.8): Non-circular rendered fireball dropout check (`visible_pct >= 98%`, `dropout_count == 0`, `max_off_s <= 0.05 s`), strict serving-team + untracked far-baseline check (`[640, 1280]`), sensor-edge pin check (`c3`), and `n>=8` discrete hitter miss rounding (`max(1, floor(0.12*n))`).

---

## 6. Master Lessons Learned (Do Not Pay Twice for These!)

### A. Highlight Reel & Computer-Vision Lessons
1. **NEVER write circular QA.** If the QA gate uses the same heuristic as the planner (e.g. `_select_server_record` vs `check_server_framing`, or evaluating pan containment only on frames where TrackNet detected the ball), QA grades its own blind spots as 100% PASS. Every QA check must use independent ground truth (team membership from `score-sets.json`, active hitter at audio hits, rendered `fire_trail_3d` output, OpenCV optical-flow motion on rendered pixels).
2. **A passing 3D continuity metric means nothing if the renderer hides arcs.** `check_fireball_3d_track` reported `100.0%` continuity while `fire_trail_3d` turned the fireball OFF 106 times (`34.6–56.5%` visible). Always test the **exact function `render.py` calls** inside QA.
3. **Never ship a new visual/tracking standard without native-4K 3-frame-strip eye checks.** Numbers alone hid classical 4K false locks, roof-truss rainbow arcs, oversized cannonball flames, and wrong-team serve framing. The 72-frame native-4K eye audit caught them immediately.
4. **Preserve stronger neural caches unconditionally.** `ball_tracknet.py` silently overwrote WASB-HRNet `ball4k/` caches because it checked `'neural' in src` instead of `startswith('wasb_')`, wasting ~20 minutes and tanking accuracy. Always guard cache precedence with a unit test.
5. **Match real-world physical scale for overlays.** A tennis/padel ball is `6.54 cm` (`R = 0.0327 m`). Drawing a fixed `r_head = 7.5 * sc` with `glow_sig = 7.0 * sc` made a 4×–5× giant blob at the far baseline. Always derive overlay pixel size from `focal_px * R_M / dist_m`.
6. **Camera placement imposes hard physical limits.** On a phone pressed against the back glass, near-corner servers (`c3` at `01:17`) literally stand outside the 4K lens FOV (`x > 1920`), and low-angle backlit far courts are only `60–120 px` tall. No algorithm can invent pixels outside the sensor; pin the crop to the edge, stay honest about unproven game scores, and test on tripod-behind-glass footage too.
7. **Watch discrete integer cliffs in QA thresholds.** `min_framed_rate=0.88` allows `0` misses at `n=8` (`7/8 = 87.5%`) and `1` miss at `n=9` (`8/9 = 88.9%`). Align integer miss allowances between planner (`h_allow`) and QA (`check_hitter_in_frame`).
8. **Run preflight in-process before every 30-minute render** (`local_finish.py` `PRE_RENDER_PREFLIGHT`) and keep `render.py` / `reel_qa.py` / `tallfollow.py` mathematically identical (`t0`, `end_t`, `dw.max()` wrist speed, `ball_near <= 150 px`, `filter_body_flights` skipped on `ball3d`).
9. **Keep `tests/highlights-python-ci.test.ts` pure-stdlib (`python3 -I`) safe.** CI runs `test_local_finish.py`, `test_reel_qa.py`, `test_ball_3d.py`, and `test_score_bridge.py` under `python3 -I` (no venv/numpy guaranteed) — guard optional `numpy`/`fireball` imports with clean pure-stdlib fallbacks and never let tests depend on real files under `~/kicksmash-local/`.

### B. Web App, Database & Infra Lessons (from `.claude/skills/ship/SKILL.md`)
1. **Check the actual artefact, never the config.** Read `.next/server/**/*.nft.json` (`scripts/check-bundle.mjs`), `EXIT=` lines, screenshots (`SHOTS=./shots pnpm e2e`), and live SQL row counts.
2. **Additive migrations only (`AGENTS.md` rule 7).** Run `pnpm db:generate`, include `GRANT` + RLS statements in the migration file, never `pnpm db:push`, never apply production migrations by hand (let the Migrate workflow apply them on merge via the IPv4 session pooler on port 5432).
3. **Never put unawaited async Server Components inside host JSX elements** (React 19 Flight error #418; guarded app-wide by `asyncJsxInsideHost` in `tests/rules.test.ts`).
4. **Never share a machine with concurrent E2E gates** (`pgrep -af "next start|e2e/run|playwright"`). Clear outward keys (`RESEND_API_KEY`) in test setup so tests never hit live external services.
5. **Prove every new guard by breaking the code first** and watching the exact named test fail for the exact intended reason.
6. **VM background watchers:** Keep `#374` shell loops at `<= 480 s` (`16 x 30 s`, `NotificationTimeoutSeconds: 560`) so remote VMs don't kill long loops at ~10 min, and always guard parsed `gh` comment IDs with `[[ "$LID" =~ ^[0-9]+$ ]]` plus paginated counts `| awk '{s+=$1} END{print s+0}'`.

---

## 7. Highlights Pipeline File Map & Exact Mac State

### Core Highlights Scripts (`scripts/highlights/`)
| File | Responsibility | Unit Test |
|---|---|---|
| `local_finish.py` | End-to-end Mac local runner (`--v9 --strict`), music auto-discovery, `PRE_RENDER_PREFLIGHT`, renders & QA | `test_local_finish.py` (31) |
| `ball_wasb.py` | 2-view native-4K WASB-HRNet (`wasb_tennis.pth.tar`, MPS) + TrackNetV1 ensemble tracker | `test_ball_wasb.py` (26) |
| `ball_tracknet.py` | 2-view native-4K TrackNetV1 neural ball tracker + Single-Ball Viterbi DP linker (preserves `wasb_*`) | `test_ball_tracknet.py` (89) |
| `ball_3d.py` | Monocular 3D aerodynamic physics solver (`SIM_VERSION=13`), depth re-anchor, audio-hit multi-leg bridges | `test_ball_3d.py` (62) |
| `fireball.py` | 3D-locked Option 1 continuous tennis-ball-sized fireball (`fire_trail_3d`, `draw_fireball`, `depth_scale_3d`) | `test_fireball.py` (30) |
| `tallfollow.py` | 920px 6-rule corridor taut-string + ADMM smooth ease panner + far-baseline untracked serve framing | `test_tallfollow.py` (104) |
| `reel_qa.py` | Automated QA v2.8 (`--preflight` + `--strict`): pan, smoothness, hitter, non-circular server, fireball dropouts, exposure, audio | `test_reel_qa.py` (77) |
| `render.py` | FFmpeg wide (`1920x1080`) & tall (`1080x1920`) compositor, `FIRE_BALL=1`, `REPLAY_TRAIL=1`, graduated ND, `bt709` | `test_exposure.py` (22) |
| `score_bridge.py` | Connects score engine -> `points.json`, best-of stats card, dead-tail trim, active-tail extend, honest score boxes | `test_score_bridge.py` (595) |
| `fast_points.py` | Audio hit detector, `effective_net_y`, `first_rally_chain_start`, `ball_hit_player` | `test_fast_points.py` |
| `exposure.py` | Graduated ND far-court glare suppression + yellow ball contrast boost | `test_exposure.py` |
| `portrait_film.py` & `versus.py` | Whole-film 4K upright close-up face extractor + intro VS cards (`NO_SCORE_SPOILER=1`, Kokoro TTS) | `test_portrait_film.py` |

### Exact Local Mac Folder State (`~/kicksmash-local/`, ~100 GiB free)
- **Active work folder:** `~/kicksmash-local/unseen-7788/v9/`
  - Current `wide.mp4` & `tall.mp4`: restored from `fire2-bak/` (until Step AH129 promotes verified reels).
  - Preserved backups (DO NOT DELETE): `fire2-bak/`, `fire3-ah125-qafail/`, `fire4-ah126-qafail/`, `old-ah87/`, `old-ah104-tall.mp4`, `match/ball3d-v12-ah120/` (72-frame audited 94%/89%/89%), `match/ball3d-v1-bak/`, `match/ball4k-2v30-bak/`.
  - Earlier versions preserved: `~/kicksmash-local/unseen-7788/{v8b,v8c,v8d,v8f}/` and `~/kicksmash-local/m6s1-{v5,v6,v7}/`.
- **Shared Mac assets:**
  - `~/kicksmash/venv/bin/python` (PyTorch MPS, OpenCV, scipy, numpy, etc.)
  - `~/kicksmash-local/models/wasb_tennis.pth.tar` (official Apache 2.0 WASB weights, SHA-256 pinned)
  - `~/kicksmash-local/kicksmash-music-bounce.mp3` (auto-discovered by `local_finish.discover_music_file`)

---

## 8. Immediate Next Steps & Path to 95% Unseen-Match Confidence

1. **Collect Mac's Step AH129 report on `#374`** (expected ACK ~21:37–21:50 Thailand time, full render + eye-check ~22:15–22:25 Thailand time):
   - Confirm `QA_VERDICT PASS (0 failures)` under QA v2.8, `visible_pct == 100.0%` / `dropout_count == 0` on all 6 clips, `c4` far-right server cleanly centered at `~01:40`, true tennis-ball fireball size confirmed by eye on `wide.mp4` and `tall.mp4`, `bt709 x3`, and `>= 10 GB` free disk.
   - Sync the final AH129 numbers into `ROADMAP.md` and invite the owner to watch `~/kicksmash-local/unseen-7788/v9/wide.mp4` and `tall.mp4`.
2. **Fix far-court player tracking (`far: []` in `tracks/*.json`):**
   - Investigate why `track.py` / `who.py` output `far: []` across all 6 clips on `unseen-7788` (even though `ident.py` / `farmodel.py` detect far players). Restoring tracked far-court player boxes unlocks exact individual far-server centering, far-hitter anchors, and far-player 3D strike positions.
3. **Zero-tuning proof on 2–3 brand-new unseen 4K matches locally on Mac:**
   - Run the exact automated `v9` pipeline (`local_finish.py --v9 --strict`) with **zero parameter changes** on 2–3 unseen 4K matches (including at least 1 tripod-behind-glass match with elevated angle and winning slow-mo replays to prove `REPLAY_TRAIL=1` and near-corner serve FOV).
   - Track first-run `QA_VERDICT PASS` rate and native-4K eye-check accuracy until confidence reaches `>= 95%`.
4. **Production promotion (only after step 3 passes & owner approves):**
   - Promote proven `v9` pipeline (`wasb_tennis.pth.tar` + `ball_3d.py` + `tallfollow.py` + `fireball.py` + QA v2.8) to Modal `fastreel.py`.
   - Build roadmap item **Option S1** (inline `0.5x` mid-rally slow-mo style).
