---
name: ship
description: The sequence for shipping a change to Kicksmash, from branch to merged. Use when starting any change, before pushing, when a pull request goes red, and after a merge. Encodes the gate, the suite map, the migration rule and what only the owner can do.
---

# Shipping a change

The order below is why a pull request is green the first time. Each step exists because skipping it
once cost a red run, a review round, or a production fix.

## What to optimise for

**Wall clock first, credits second** (the owner's standing order). They are usually the same thing:
what wastes time is rework, and rework costs both. So the gate is not a tax on speed, it is how speed
is bought: two minutes locally beats a four-minute CI round plus a review round plus a re-merge.

What this means in practice:

- Run independent things at once: batch tool calls that do not depend on each other, and put a build
  or a browser run in the background while reading or writing something else.
- Never re-verify what the gate already proved. Trust a green check instead of repeating it.
- Run the suites the change can break (`GATE_E2E=auto`), not all sixteen out of habit.
- Decide the routine things and say what you assumed. Only stop for what is genuinely the owner's
  call: a migration, identity or personal data, behaviour people rely on, anything outward-facing.
- One pull request per area, auto-merge on, then move to the next thing rather than watching CI.
- Credits second means: do not spend them on speculative work, and never spend them twice. It never
  means skipping a check, because a red run costs more wall clock than every check put together.

**And every change improves scalability or leaves it alone** (AGENTS.md rule 12). Plan it in from the
start: the cheap version of a query, a fan-out or a table is chosen while designing, not retrofitted
after it is slow.

## Before writing code

1. **Start from main.** `git fetch origin main && git checkout -B <working-branch> origin/main`.
   A branch started from a stale main is the one reliable way to make CI pass and main go red.
2. **Read the rule you are about to change.** `AGENTS.md` has the code map, the twelve rules reviews
   enforce, and the two recipes: "Adding a feature" and "Adding a channel". `docs/DECIDING.md` says
   whether a request should be built at all; `docs/VISION.md` says who it is for.
3. **Know what needs the owner.** A migration, anything touching sessions, identity or personal data,
   anything changing behaviour people rely on, and anything outward-facing (an email, a post, money)
   is the owner's decision, not a build. Ask before, not after.

## While writing it

The recipe is in AGENTS.md under "Adding a feature": the rule in `src/lib/domain/` with a unit test
first, the rows in the file for their domain under `src/db/schema/`, the write through an action or
`src/lib/api/operations.ts` with its `OpContext` channel, then the screens, then the proof. Copy goes
into en, ru and es in the same change.

## Before pushing

```bash
GATE_E2E=auto bash scripts/gate.sh
```

Typecheck, lint, schema versus migrations, the unit suite, then a production build and only the
browser suites this change can break (`node scripts/suites.mjs --why` explains the choice; a path no
rule claims runs all sixteen, which is the safe default, never something to "fix" by adding a rule).

A Claude Code hook runs the gate without the browser suites before any `git push` and blocks the push
when it fails, so a push from Claude Code carries a green typecheck, lint, drift check and unit suite.
Antigravity and other coding agents do not run `.claude/settings.json` hooks, so run `GATE_E2E=auto bash scripts/gate.sh`
directly before pushing (and if a low-CPU VM's shell command timeout interrupts single-worker `vitest` — Vitest defaults to 1 worker on 2-vCPU VMs — run the fast gate checks + `pnpm exec vitest run --maxWorkers 2 --shard 1/2` and `--shard 2/2` + `node scripts/check-strays.mjs` in separate commands, while CI still runs the single-worker and real-Postgres suites). The browser suites are always yours to run: the hook cannot afford them on every push.

**When the schema changed**, the gate's drift check fails until the migration exists. Then:
`pnpm db:generate`, and commit `drizzle/`. That is all. **The Migrate workflow applies it to
production when the pull request merges** — do not apply it by hand, because a migration applied by
hand is one the workflow then skips, and the two end up disagreeing about what production holds.
The migration file carries the `GRANT` and the two Row Level Security statements itself, because the
workflow applies the file and nothing else. `pnpm db:push` stays disabled: drizzle-kit would drop
the policies. This is AGENTS.md rule 7.

**`docs/MIGRATIONS.md` is the owner's page on all of it**, including step 4, which records the seven
runs it took to prove the workflow and what each failure taught. Read it before proposing anything
about migrations, the Supabase connection's rights, or which credentials a session needs. The
by-hand path through the Supabase MCP survives for repair only, never as the normal way a migration
lands and never for reading: reading goes through `/api/admin/sql` (below).

## The pull request

One per feature or area. The body says what changed, why, whether anything is product-visible, and
which checks ran. Then, while CI runs:

- Turn on auto-merge (squash) so it lands the moment CI is green.
- Read your own diff adversarially and fix what you find on the same branch.
- CI adds one thing the gate cannot: the unit suite a second time against a real Postgres, where a
  `Date` in a raw `sql` template fails and PGlite would have let it pass.

**Red CI is work now**, whatever else is in flight: fix it and push, or say once exactly what is
blocking. Never skip, disable or quarantine a test to get green. "Flake" is not a root cause.

## After the merge

Squash-merge, then `git fetch origin main && git checkout -B <working-branch> origin/main` before the
next change. Check `/api/health` after the deploy. End a batch of work with three lines to the owner:
what shipped, what is next, what needs the owner.

## What only the owner can do

Merging (nobody else may approve or merge), repository settings, creating accounts, paying for
anything, and any outward-facing message. The branch protection ruleset on `main` requiring the CI
checks is theirs to set, and it is what makes auto-merge work at all.

## What this project has already paid to learn

Every line below is here because breaking it cost a red run, a wrong claim to the owner, or money.
**Add to this list the moment something finally comes out right** — while you still remember what the
wrong version looked like. A rule written a day later is a rule written vaguely.

Prefer the enforceable form. A check that fails is worth more than a paragraph nobody opens: if a
learning can be a test, a gate step or a script, make it one and put the story in its comment.

### Check the thing, not the description of the thing

- **Switching between coding agents (7 December 2026):** Antigravity auto-loads `AGENTS.md`; Claude Code auto-loads
  `CLAUDE.md` and `.claude/settings.json` hooks. Keep standing orders summarized at the top of `AGENTS.md`, keep
  enforced checks in repo scripts (`tests/rules.test.ts`, `scripts/gate.sh`) and CI rather than hooks alone, keep
  all project memory in git, and coordinate the Mac lab through GitHub issue #374 without agent-specific messaging IDs.
- **Epidemic Sound live API mismatches (7 December 2026):** `isPreviewOnly` is `true` on downloadable search and
  collection tracks (documented known issue), `/tracks/{id}/highlights` returns `from`/`to` in milliseconds while
  `beats` and `duration` are in seconds, and `/tracks/metadata` returns a JSON list rather than a dict
  (`scripts/highlights/test_epidemic.py` guards all three).
- **A whole film's sound is cheap; its picture is not.** `ffmpeg -map 0:a:0 -vn` read the sound of a 40 GB 4K film
  on the store in 25 s (27 November 2026), because the demuxer skips the picture. Choose from the sound, then decode
  only the chosen stretches. A dry run of the reel job can stop at "players" for names: put the answer in
  `<out>/names-answer.json` and run the same request again; every step before it is saved. And `modal` here needs
  `pip install 'modal[api-proxy-support]'`, or it says only "Could not connect".

- **A gate shares the machine with nobody.** Two full gates hung in the browser step for over 100
  minutes on 9 November 2026 while agents ran their own builds and browser suites beside them; each
  suite alone then finished in 11 to 148 seconds. Run the gate only when no other build, server or
  browser run is alive (`pgrep -af "next start|e2e/run|playwright"`), and find a hang suite by suite
  with `E2E_ONLY=<suite>` under `timeout`.
- **Hiding a form once its job is done also hides its confirmation.** "No entry form for a player
  already entered" unmounted the form that showed "You are in Gold" the moment the page refreshed.
  Keep the component mounted and pass the state (`alreadyIn`), so it keeps what it just showed.
- **A test never reaches a real outside service.** The unit suite never cleared `RESEND_API_KEY`, so in a
  shell that held the live key every unit run, the gate's included, sent the notifications its tests
  trigger through the real mail service. CI has no key, so nothing ever went red. `tests/helpers/setup.ts`
  now deletes it; a new outward key gets the same line there before its first test.
- **A fact written down is not a fact in the code.** On 30 November 2026 Roteo opened `media.roteo.ai` for request
  bodies up to 32 MB. The roadmap, an X article and a Substack post said so; `serve_reader.py` still said
  `api.roteo.ai` (4 MB), and a test pinned it there. On 3 December 43 of 44 point-reader requests got 413 and the
  owner had to point it out. When a document records a change of a service, change the code in the same pull
  request, and give it a test that fails on the old value (`test_serve_reader.py` checks the Roteo address now).
- **Read the build output, never the build config.** 18 MB of `@electric-sql/pglite` — the test
  database, which `createPgliteDb()` throws before importing when `onVercel()` — shipped inside every
  route while `next.config.ts` looked correct. It went unnoticed until Vercel's function storage hit
  75% of 10 GB. `.next/server/**/*.nft.json` is what a route really carries. `scripts/check-bundle.mjs`
  reads it, the gate runs it after every build, and it fails on dev-only packages and fat routes.
- **`"/**/*"` does not match `"/"`.** The first fix for the above left the landing page — the busiest
  route there is — carrying all 18 MB while every other route shed them. The numbers caught it; the
  config still looked right. Give the root its own key.
- **Open the picture before theorising.** A click timing out on `/coach/students` got two rounds of
  guesswork about selectors; the screenshot showed a header overflowing 390px, three screens away from
  the failing click. `SHOTS=./shots pnpm e2e`. For anything visual, look first.
- **Quote the gate's own `EXIT=` line.** A backgrounded gate can exit 0 while the run inside it printed
  `EXIT=1`. Never call a check green from the wrapper's exit code.
- **A script nothing runs is a script nobody has checked.** `scripts/migrate.ts` passed the typecheck,
  the lint and the whole gate, and then failed on its first real use: tsx compiles it to CommonJS,
  where a top-level `await` is a build error, so esbuild refused the file before one line ran. The
  typecheck reads a file, the build leaves this one out, and no test imports it — so "green" said
  nothing about it. Every entry point the gate does not execute needs one cheap run that proves it
  loads: `scripts/check-migrate-runner.mjs` runs the real `pnpm db:migrate` with the database
  variables blanked and demands the script's own refusal and exit 1. Two seconds.
- **An address is only right on the machine that will use it.** `docs/MIGRATIONS.md` told the owner to
  copy Supabase's direct connection, "not Session pooler", with a confident reason: a pooler shares
  one connection, so it cannot run a migration. That is the *transaction* pooler on port 6543. The
  *session* pooler on 5432 gives each caller its own connection and is fine. Worse, the direct
  address carries an IPv6 record only, and a GitHub Actions runner has no IPv6 route, so it could
  never connect at all. The address was correct from a laptop and unreachable from the one machine
  that needed it. Before writing an address into a runbook, ask what will dial it and from where.
- **A value nobody can read back needs the code to describe it.** Six Migrate runs failed for six
  reasons, and the last one was a secret that was not a URL at all. Nobody can read a GitHub secret,
  so every round was a guess about a string. `scripts/connection-hint.ts` now reports the value's
  shape — its length, what comes before `://`, whether it holds a space or a quote, how many `@` it
  has — and never one character after `://`, which is where the password lives. Tests prove both
  halves. When a check depends on a value you cannot see, make the failure describe it.
- **Count the queries before you fire them.** Twelve small production questions in one session is
  twelve interruptions for the owner, because each one is a permission prompt on her screen. One query
  with `json_build_object` answers five questions at once. Batch first, ask once.
- **Ask the database before describing blast radius.** A broken notification string was reported to the
  owner as having reached people's phones. There were zero clubs, so it had reached nobody. One query
  before the sentence.
- **A role under Row Level Security sees no rows, and Postgres does not say so.** The read-only query
  door shipped with four locks, a test on every column grant, and a production check that the role
  could not read a token. Nobody ran a count through it. It answered "0 players" while production held
  48, and a standing order already sent the next session to it. A check that a role *may* read a
  column is not a check that a query *returns* rows: `tests/readonly.test.ts` now counts players
  through the door's own transaction on a database built from the real migrations. And call a tool
  yourself once before writing the rule that sends somebody else to it.
- **What was typed into production by hand is not in the repository.** The three scheduled jobs lived
  only in `cron.job`, with the secret in their text, until migration 0069; and 50 of the app role's
  table grants existed only in production until migration 0075, while every migration file looked
  complete. A database rebuilt from GitHub would have run no jobs, and `kicksmash` could have used
  none of those tables. Compare production with a database built from the migrations
  (`createTestDb()` is one) before calling anything "in the repository", and make the comparison a
  test: `tests/cron-jobs.test.ts` and `tests/security.test.ts`. The same holds for the default
  privileges (what a new table grants, and to whom) and for the login role `kicksmash_agent`: both
  exist only in production (docs/OPERATING.md, "Security at a hundred real players").
- **A line in `.claude/settings.json` is not the permission a connector tool runs under here.** The
  file has allowed `mcp__Supabase__execute_sql` since 7 September, and every call still waited for
  the owner: in this cloud a connector tool's approval is set on claude.ai, under the connector's
  tool permissions. Read the file as a wish, and ask what happens. An allow line also covers the
  whole tool, never one kind of call: `execute_sql` allowed is a `DROP TABLE` allowed, which is why
  no read-only list can hold it. The owner keeps the two Supabase lines (24 September); they change
  nothing while the connector asks.
- **A test of every control is not a rehearsal of the day.** `e2e/tournament.mjs` clicks each part
  of a tournament once and passed. A weekend played through as its people on a phone (26 pairs, two
  categories, four courts, a withdrawal, the knockout, the podium; 24 September) found nine things
  that suite never could: a score typed as "my games first" gave the match to the other pair, a
  player's own matches sat seven screens down, "to be decided" filled the afternoon, the end of the
  weekend led with four free courts. Before telling the owner a flow is ready for real people,
  play it end to end as each of them, look at every screen, and write down what a person trips on.
- **A draft that looks like a fact misleads.** The first page's card fills in from the form, and the
  form fills the date from the player's usual slot, so a returning player opened the page and saw
  a card for a match on 28 September that did not exist. Anything that shows a guess in the shape
  of a real thing must say it is a draft.
- **A player's request is measured against the rules like any other.** The card went onto the first
  page because Erik asked for it there; `docs/DECIDING.md` rule 1 (one job per screen, nothing extra
  above the fold) already said no, and nobody checked. The owner took it off a day later: the first
  page is the ten-second match, and the card's job is sharing after the match. Build what a note
  needs, in the place the rules allow, and say so in the thank-you when it differs from the ask.
- **A delete follows every foreign key, so a merge must move every one first.** `mergePlayers` moved
  the six tables somebody listed by hand, then deleted the duplicate rows, and the database did the
  rest: `on delete cascade` took a student's place on a coach's list and their packages, `set null`
  blanked a note's author. Four merges ran on it the morning it was found, and one answer could not
  reach Erik. A list of tables written by hand is out of date the day a table is added; read the
  foreign keys from the schema (`playerReferences`), and before any code deletes a row, ask what else
  points at it.
- **Write the regression test with the fix, in the same pull request.** The test that catches a
  notification rendering as its own message key took twenty minutes, and was written after the bug
  rather than with the feature that introduced it.
- **When you break the guard, check the test fails for the reason you think.** A test for "a rejected
  club is never shown" set `rejectedAt` *and* flipped `source` to `claim`. Deleting the whole
  rejection check left all ten tests green: the row was failing the other half of the condition, so
  the test proved nothing about the line it was written for. A fixture that satisfies two reasons to
  fail tests neither. Set up the row so the guard under test is the only thing standing between it
  and the wrong answer, then break the guard and watch that named test go red.
- **Prove a new guard by breaking the code.** A check you have never watched fail is not a check. Put
  the bug back, watch it catch it, then restore.
- **`git checkout -- <file>` restores nothing for a file git does not track yet.** A break-and-restore
  probe on the new `src/lib/domain/passkeys.ts` ran `git checkout` to put the guard back, git said
  nothing useful, and the guard stayed broken until `git status` showed `??` (12 October 2026). Copy a
  new file to the scratchpad before breaking it, restore from that copy, and grep the restored line.
- **A cookie deleted is a challenge used once only for an honest browser.** The passkey ceremony's
  challenge lives in a signed cookie, and the answer deletes it. A copy of that cookie sent again
  inside its five minutes still opened, and a synced passkey (Apple, Google) counts nothing, so its
  counter could not catch a replay either. The answer now spends the challenge on the server, once
  (`spendChallenge`, a rate row with a limit of one); `tests/passkey-ceremony.test.ts` replays the cookie
  with the same answer and with a fresh signature.
- **A rate row is a window, not a "once".** That spend was `takeRate(..., "day", now)`, and a rate row
  belongs to one UTC day, so the same cookie and answer sent again just after 00:00 UTC, inside the
  five minutes, met a fresh row and signed in again (review, 12 October 2026). The replay test passed
  because it never crossed a day. A "once" keyed by a rate row dates the row by the thing itself (the
  seal's own expiry), never by the attempt, and its test crosses midnight (`vi.setSystemTime` to 23:59,
  then 00:01).
- **Change a signature in the middle, never its last character.** A test of "a tampered seal is
  refused" that changes the last character of 32 bytes in base64url can decode to the same bytes,
  because that character carries two bits nobody reads. The seal then still opens, and the test goes
  red by chance with the check in place, which invites somebody to weaken it. Flip the first
  character, or put another value under the old signature.
- **A library's check of an answer is the library's list, not yours.** `verifyRegistrationResponse`
  compares the answer's `id` with its `rawId`, never with the credential id inside the signed data,
  which is the one it hands back. A crafted save with a 3000-byte id there reached the insert, failed
  as a server error, and put the public key in the log through the query's "params:". Check what you
  store against what the request said, and give a failed query of a secret a message of its own
  (`quietPasskeyError`).
- **Chromium's virtual authenticator counts each use, and a copy of its passkey keeps the old count.**
  `e2e/passkeys.mjs` copies one passkey into three browsers with `WebAuthn.addCredential`, as a phone's
  password manager does. A real synced passkey reports 0 every time; the virtual one goes up, and the
  server refuses a count that did not go up. Take each copy from the browser that used it last.
- **Chromium's virtual authenticator answers a waiting conditional request by itself, at two moments.**
  The autofill on the own name field (28 October 2026) starts `navigator.credentials.get({ mediation:
  "conditional" })` when the page loads. A real phone waits for the player to pick the passkey above the
  keyboard. The virtual authenticator picks at once when it holds a passkey as the request starts, and
  when a field with the `webauthn` token takes the focus. A passkey added while the request waits
  answers nothing until that focus; walk K in `e2e/passkeys.mjs` checks both facts before it relies on
  them. So every browser in that suite that held a passkey signed in by itself, and the walks of the
  button failed on a page that was already signed in. Those walks now take a browser that says no to
  conditional mediation (`phoneBrowser({ autofill: false })`), and one walk lets the autofill sign in.
  Walk K taps the button while a request waits: it adds the passkey after the request started, and
  takes the focus off the field first. A check that a library runs after your own read
  of the same data cannot fail alone: `() => true` in place of the library's `expectedChallenge` left
  every action test green. Name such a check (`pageChallengeCheck`) and test it on its own.
- **A frozen clock makes every write the same instant, and a fake that reads late hides a race.** Two
  guards of the crew group passed with the code broken (10 October 2026): "the first group stays the
  crew's" ordered by `listening_since`, which `freezeClock` gave both groups to the millisecond, and two
  syncs "at once" never overlapped because the fake read the card after the first one wrote. Set the
  timestamps apart by hand, in both directions, and make the fake read, then wait, then return.
- **A lock is proven by a transaction the test holds open, on real Postgres.** "Two taps at once" with
  `Promise.all` passed with the `for update` removed, three runs out of three on Postgres 16 (11 October
  2026): the two claims never overlapped. The test that caught it opens the first tap's transaction
  itself, locks and writes, starts the second claim inside it, waits, then commits; without the lock
  the second claim reads nothing and sends again (`tests/play-again.test.ts`, "a second tap wait").
  PGlite has one connection and cannot show the race, so the test skips itself there
  (`it.skipIf(!process.env.TEST_DATABASE_URL)`): a pass on PGlite would read as proof it is not.
- **A rule the screen holds is not a rule.** "Play again" showed only under a result, and the server
  action checked only for a seat, so a stranger who took a free seat in a coming match could call it
  by its action id and message the whole line-up, and spend the match's one round before the real
  game (11 October 2026). A server action is a public endpoint: whatever the screen waits for (a
  score, the end, the organiser) the write checks too, in the domain, and a test calls it as the
  stranger would.
- **Two copies of one rule drift, and the copy nobody reads is the one that drifts.** `joinAsPlayer`
  (Telegram, Discord, LINE, the API) kept its own copy of the level range beside `joinWithPolicy` (the
  web, WhatsApp). The held name went into the web's path only, so every chat door seated a second
  Danny beside his held place, and AGENTS.md said `joinWithPolicy` skips the range for a record's own
  held place while the chat doors still asked it (12 October 2026). Now `joinAsPlayer` calls
  `joinWithPolicy`, and a rule a join must keep goes there once; `tests/held-name-doors.test.ts` drives
  each door. Before adding a check to one door, grep for the other functions that do the same write.
- **A refusal's way out must work at the door that says it.** The first held-name fix gave every chat
  the web's two lines: "open the match and take it" and "add your last name on My matches". On
  Discord, LINE and WhatsApp, and on Telegram without the Mini App, the match link opens a browser that
  knows nobody, so the take there made a second record, and My matches cannot be reached from those
  doors at all (review, 12 October 2026). A chat's join now takes the place for its own record
  (`takeHeld`), and its "Not Danny?" step is one every chat has. Before copying a remedy to another
  door, follow it from that door: which browser opens, and whom does it know?
- **A required argument is the check that a new caller counts.** Nothing counted a merge of two
  records, at nine doors. `mergePlayers` now takes `door` as a required option and counts itself, so
  the typecheck refuses a new caller that does not name its door. A count that must wait for the
  answer goes through a counter the request hands in (`mergesLater`); inside a caller's own
  transaction it is collected and written after the commit (`confirmInvite`), because a write on the
  pool while the transaction holds its lock waits forever on PGlite.
- **A convenience restore by id is a sign-in by id.** `restoreIdentity` had to bring back a lost
  cookie from the browser's own localStorage. It took any player id and set the session cookie. The
  match page sent the id of every seated player to every viewer of a started match. So anybody could
  become anybody seated there, the organiser too, past every limit of "That's me" (11 October 2026).
  The crew page and three tables of standings also sent ids. A React key goes to the browser in the
  page's payload, also from a server component. Now a door that makes a session takes only a value
  that the server signed for that player and that purpose (`restoreSeal`). The screens send seat ids
  or handles. A mark that lives in a cookie of its own is a mark the browser can delete, so the
  by-name mark is inside the signed session cookie. `tests/restore-identity.test.ts` calls the action
  as a stranger, and `e2e/checks/publicIds.mjs` reads every public page for a player id after the
  suites. A dev server puts the props of server components in its payload, so only a production
  build shows what a browser gets.
- **A server deletes only the cookies the browser sends it.** "Sign out" was asked to clear every
  `km_manage_<code>`, and `cookies().getAll()` looked like the list. It is not: each manage cookie lives
  on its match's own path, so a sign-out from My matches sees none of them (28 October 2026). What the
  server cannot see it shuts instead: the browser keeps the moment it signed out (`km_signed_out`), and
  a credential minted before that moment opens nothing (`predatesSignOut`). The same holds for a value
  the page's script keeps: removing the restore seal from storage is not enough, because another tab or
  a copy can put it back, so the server refuses an old seal too. And a cookie's end is not a session's
  end while a restore seal can bring it back: a sign-in by name came back with a new year each time,
  until its seal carried its end (`until`). Before promising that something ends, list every door that
  can bring it back. The review still found two more. Every push notification carries the personal
  link, so a subscription left on the phone signed the next person in, and a session by name could
  turn on reminders and get a full session from the next one. And the personal-link page adopted its
  token again on the render that the sign-out itself caused (`AdoptToken` now decides on its first
  render). A link that signs in is a door wherever it travels: a notification, an email, a calendar
  entry, the home-screen icon's start page. Grep for `personalEventUrl` and `personalPath` before you
  promise anything about a session.
- **`JSON.stringify` is not escaping.** Eight pages wrote their structured data as
  `dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }}`. A browser ends a script tag at the
  first `</script>`, also inside a JSON string. So a competition named `</script><img onerror=…>`,
  which anybody can make with no sign-in, ran its script for every visitor of /t/<slug>, and a coach's
  or a series' name did the same on their pages (found in the review of the restore seal, 11 October
  2026). Such a script reads the visitor's restore seal and personal link. Now `jsonLdHtml` writes the
  tag, and `tests/json-ld.test.ts` fails on any other `dangerouslySetInnerHTML` in src/. The session
  cookie is `httpOnly`, so a script cannot read it. The seal in localStorage is open to every script
  on the page, so a typed word that reaches raw HTML costs more since the seal.
- **An id from the browser is a name, not a relationship.** The four coach actions that take a
  student's player id (status, block, package, lesson) wrote for any id. So a coach could put any
  player on the list and send them notices and a payment QR. `onCoachList` in `src/actions/coach.ts`
  refuses anybody not on the coach's list, and `tests/coach-student-ids.test.ts` calls the actions
  with a stranger's id.
- **A hold-back is one door, not a list of screens.** A session by name gets no personal link
  (DECIDING rule 34). My matches and the manifest held it back, but the organiser's share page and
  the match's .ics download still gave it, so "That's me", then a match of one's own, gave the full
  sign-in. Now `personalTokenFor` in `src/actions/shared.ts` is the only way a screen gets the
  session's token, and `tests/by-name-link.test.ts` fails on a page that mints one itself.
- **A seat is not a game played.** The "played" guard on "Play again" counted any seat in a started,
  scored match, and joining stays open until the booked length ends while any seated player may type
  the score. So a stranger could join five minutes in, type 6-0, send the round under their own name and
  skip the organiser's level range ever after (11 October 2026). "Who played" is a seat taken at or
  before the start (`slots.joined_at <= events.starts_at`); production had no played seat taken later,
  so the rule cost nobody. When a check means "was there", ask what the door still lets in after it.
- **A rule on a column holds only while every door that writes the column holds it too.** "Seated at
  or before the start" compared `slots.joined_at` with `events.starts_at`, and any seated player could
  still change `starts_at` after the start. So a latecomer moved the start past their own seat and
  counted as having played (11 October 2026). When a guard compares two columns, list every write to
  each of them: `updateEvent` now lets only the organiser move a start already gone.
- **The organiser is a proof, not a player id.** That start guard compared `actorPlayerId` with the
  creator, and the manage link proves the organiser with no player at all (a second browser, a
  co-organiser), so the organiser could no longer correct a started match's start, and the page told
  them their "Play again" tap sent nothing while it did (11 October 2026). A rule that means "the
  organiser" takes `getViewer`'s `isCreator` (`asOrganiser`), and its test calls it with a null player.
- **A form that sends back what it shows sends a rounded value.** The edit form showed the start in
  minutes and sent it back on every save, so a note-only edit of a start with seconds, or one in an hour
  the clocks repeat, moved the start and met the guard above. Send a field only when it changed
  (`startToSend`, as the capacity already did).
- **A form's state outlives the page under it.** `useState(initial)` reads `initial` once, and the page
  renders again under the form (a live night every 20 seconds, the page after the player's own save).
  So after the organiser corrected a started match's start, a seated player's form still held the old
  start, "changed" against the new one, sent it, met the guard, and could save no note behind fields
  they could not change (11 October 2026). A field the viewer may not change shows and sends the page's
  value, not the form's (`shownStart`).
- **A look-then-make with no unique index is a race, and the fix is a lock on the thing, not the row.**
  "One game per crew hour" read "no game", then made one; two taps, or a tap and the hourly job, each
  read "no game". No row exists to lock yet, and a called-off game keeps its row, so no unique index
  fits. `lockCrewHour` takes `pg_advisory_xact_lock(hashtext(text))` on the group and the hour, as text
  (rule 1), around the look and the write; a reader that may still meet two rows orders by `created_at`.
- **`scripts/i18n.mjs` once put a key inside a nested block.** It anchored on the last key line in the
  section, and when the section ended with a block (`levelCheck.notify`), that line was inside it. The
  JSON still parsed. It now anchors on the section's own keys and reads back where the key landed.
- **A reader of free text falls through to silence, never to "keep the rest".** The crew group's
  "who's in …?" kept whatever words were left as the match's venue, so "who's in for beers at 8?" made
  a match at "for beers" and showed it on the card and the crew page. When a parser meets chat, what it
  does not recognise must refuse the whole line; only a known value may be stored.
- **Nothing but the browser step parses `e2e/*.mjs`.** A page named `d` in a file that already
  declared `d` further down made the whole core suite fail to load — typecheck does not read `.mjs`,
  lint did not catch the redeclaration, and the gate spent a build and 179 seconds of browser time
  before saying so. `node --check e2e/<suite>.mjs` costs a second and answers the same question.
- **A check that a control renders is not a check that it works.** The landing page's "Played before?
  Get your matches back." door was dead for seven days on the busiest page in the app, and two browser
  checks named that exact line the whole time: one counted the element, one clicked it open and read
  that the input was visible. Neither ever typed an address and pressed the button. Every door gets one
  check that goes all the way through and waits for the answer the far side sends — an unknown address
  answering "We don't know that email yet" proves the handler ran; a visible input proves nothing.
- **A place in `page.content()` is not a place on the screen.** "Upcoming comes before the personal link"
  compared two `indexOf`s in the page's source and went red in CI with the screen right (11 October
  2026). The source also holds React's inline payload, whose messages carry the same words. On a busy
  machine hydration can start while that payload is still arriving; React then replays the suspended
  `<main>`, meets its own `<h1>`, throws error 418 and renders the page again, after the scripts. Main
  does it too. Read order from the elements (`headingOrder` in `e2e/core.mjs`). To see the 418 locally:
  the CI browser (`playwright install chromium-headless-shell` into a scratch `PLAYWRIGHT_BROWSERS_PATH`)
  and four busy loops on the CPU, then load a signed-in `/me` in fresh contexts: 1 to 2 in 50. On
  demand: a proxy in front of `next start` that sends the first 30,000 bytes of the document, waits
  1.5 s and trickles the rest — or pauses right before `MyMatches`'s Flight chunk. Fixed on 8 December
  2026: React 19's `replayBeginWork` on a suspended `HostComponent` (`<main>`) does not reset
  `nextHydratableInstance` when an unawaited async Server Component (`MyMatches`) sits directly inside
  `<main>` as a lazy `"$L…"` Flight child; awaiting async Server Components before returning host
  elements in `src/app/me/page.tsx`, `src/app/p/[token]/page.tsx`, and `src/components/MyNumbers.tsx`
  removed the 418 across every Flight chunk split and trickle test, and `tests/rules.test.ts` guards
  against regressions. Still read order from the elements (`headingOrder`), never from `page.content()`.
- **A picture in a message is checked where it will be read from.** The thank-you for a shipped note can
  carry a picture of the change (`publicImage`, a file in `public/built/`). The desk refuses the picture
  until the file answers on the live site (`picture_not_live`), because the link goes to a person: a
  note marked before the deploy would have sent a link to nothing. Order: ship the pull request with
  the picture, wait for the deploy, then mark the note. Take the picture at phone width from the test
  database or from a public page with no player on it, and keep it small (the first one is 19 KB).
- **A `<Link>` does not move `document.referrer`.** The feedback page wrote down the screen a player came
  from by reading the referrer. That held while people reached it from a full page load. The footer link is a
  `<Link>`: no new document loads, so the referrer still named the page the visit began on, and every note
  from the new door would have carried the wrong screen. The door now sends the screen itself (`?from=`),
  and the core suite sends a note from `/clubs` and reads the row. When a value comes from the browser's
  navigation state, send a note through the real path and read what was stored.
- **A path can hold a key.** `/p/<token>`, `/<code>/i/<invite>` and the two manage links carry a secret in
  the path, and "keep the path with the note" would have put that secret in a table that more people read.
  `screenOf` (`src/lib/feedback/screen.ts`) names the segment in its place. Before a path is stored or
  logged, grep `src/app` for the routes whose folder is `[token]`, `[invite]` or `[manage]`.
- **A Date in a raw `sql` template is rule 1, and the local gate cannot see it.** PGlite accepts one
  and postgres-js throws `Received an instance of Date`, so the gate goes green and CI's real-Postgres
  run goes red twenty minutes later — which is exactly what happened to `coachBookContents`. Use
  `gt(lessons.startsAt, now)`; `tests/rules.test.ts` now fails on a bare `${now}`-shaped interpolation
  inside a `sql` template, so the gate catches it on the machine that wrote it.
- **A reel's test request is the request the app would send.** A dry run of a film from 24 November
  named one match, and the reel put the second match's rallies (other pairs) under the first match's
  names; the app's own start (`fastReelStart`) names every match of the same people that morning, and
  with both the job split the film right. Build a dry request from the matches production holds, never
  by hand from memory.
- **Measure a reel's timing against the frames, not against another detector.** Serves marked by eye on
  28 November 2026: the sound hears the first hit 2.9 to 3.8 s after a near serve, so two clips of six
  opened after the serve. Longer leads (6 and 7 s) were tried and measured the same way: the sound then
  took the knocks and bounces before the serve as the rally, and two clips opened 7 to 9 s early, which
  is worse. Shorter no-flight pauses moved serves to the end of the rally (the bounces before a serve
  are flights to the ball tracker). The serve needs a detector from the picture; no lead fixes it.
  What finally worked (same day, same marks): a model that reads the clip in steps (scan, zoom, check
  the receiver plays the ball), `serve_reader.py`, at $0.15 a clip on Opus; one sheet per moment to
  Haiku or Sonnet was wrong most of the time, and a stepwise Sonnet quit after three sheets. The
  marks themselves were wrong twice (a feed taken as a serve, a serve out of the picture missed):
  check a surprising disagreement in the frames before you trust either side.
- **"Everybody was told" means everybody with an address.** Erik asked twice in one hour why the
  players got no email for his match. The match's notices all ran through `participantsWithEmail`,
  and six of the fifty-six people in the database have an address at all — so "the line-up is
  complete", "the time moved" and "it is off" reached almost nobody, silently, for months. The
  coach's book had already paid for this exact lesson: sixteen notices behind `if (p.telegramId)`,
  and `tell()` was the answer, because it takes the person and not a channel. When you add or read a
  notice, ask who on the roster it cannot reach and route them. Never route around somebody who
  switched a channel off: that is a choice, not a gap.
- **A commit while a background job holds a file takes the job's version.** A break-and-restore probe
  had the fix reverted for ninety seconds, and `git commit -a` in that window put the bug back into
  the branch with an unrelated change. Commit named paths while anything is running, and read
  `git status` before `-a`.
- **An environment variable on Vercel is not a switch that needs no deploy.** A running deployment
  keeps the variables it was built with, so `SCRAPE_DISABLED` changes nothing until a redeploy. The
  brief for the court-times read asked for a switch "with no deploy"; the one that does that is a
  row the code reads each run (`scrape_off_<platform>` through `POST /api/admin/metrics`). When a
  switch must act now, put it in the database and keep the variable as the slow one.
- **A platform sells one free hour as several rows.** Playtomic lists each free start once for every
  length it offers (60, 90 and 120 minutes) and a new start every 30 minutes, so adding up the rows
  said 156 court-hours for a club that has 30, and drew one start as three chips. A cache of free time
  keeps each court's union and counts the courts in each piece (`freeSlotsFromScrape`). The trimmed
  fixture of four rows a court could not show it; a full day in the platform's own shape did.
- **Seed the row the way production made it.** Every test of the court-times job seeded `booking_url`
  and `booking_platform` by hand, and the directory import writes neither, so fifty green tests
  described a job that read almost no club (10 October 2026). Run the import's own statement in the
  test (`node scripts/import-clubs.mjs --sql`) before asking which rows a query finds.
- **The browser suites' server has none of the directory's clubs.** No file in `drizzle/` inserts
  the directory; the ones that name it (0081, 0097) only update rows production already holds. So a
  suite's PGlite has no WAREHAUS.club and no club but the ones a suite claims. A paste of "Warehaus Sun 12 Oct …" that read the club in every unit test (each seeds
  its own rows) came back with the venue empty in the browser (11 October 2026). A browser check that
  needs a club the reader knows uses the one `e2e/clubs.mjs` claims, and a check of a club nobody
  knows says so in its comment.
- **A fake clock in whole numbers hides what the real one does.** The court-time frame gave each
  request the time left to its deadline as its timeout, and `AbortSignal.timeout` throws on anything
  but a whole number. `performance.now()` always carries a fraction, so every request that started in a
  lane's last ten seconds died before it left, and four Playtomic clubs an hour showed "not available
  just now" (10 October 2026). Every test clock counted in whole milliseconds and saw nothing. A fake
  clock starts and steps with a fraction (`1234.567`, `1190.123`) wherever the real one is
  `performance.now()`, and a value that goes to a timer API is `Math.floor`ed where it is made.
- **A failure that keeps no cause costs a day to explain.** The cache said "error" and nothing else,
  so three diagnoses argued over a network fault, an abort and a timer. A failed row now keeps `why`,
  the step and the error's class or status, and never the message: a message can carry a link. A
  class has a class's shape (a capital, then letters): a rule of "any word" kept "no" out of
  Playtomic's "club page: no answer in 10 s".
- **A mark that only the new code writes misses every row the old code left.** The catch-up for the
  176 items a dead key failed took only rows marked `REQUEUED_ERROR`, and only its own restore wrote
  the mark. The code in production put the same rows back with no mark, and a refusal left new posts
  unmarked too. So a key set before the merge would have left all of them to the newest-first queue
  (review, 11 October 2026). Select by what happened, here a post older than the newest refusal
  (`draftRequeued`), and keep the mark as one more way in, never the only one.
- **What a run leaves for the next run goes first in the next run.** The court-time frame left a club
  that its deadline cut short unwritten and due, and the oldest cache goes first, so a club too slow
  for the budget was cut on every run and no club behind it was read. A deferral needs a next visit
  that can end another way: the lane's first club in a fair run (30 s or more) goes to the back,
  written as "timeout", or over a good read of its link with that read kept (`tests/scrape.test.ts`,
  "never starves"; `keepsGoodRead`). Not on a very short run:
  writing its first club erased a good cache for an hour ("cut on a busy tick"). And not "the whole
  45 s" either: the push job passes 50 s less its own work, so a tick over 5 s never counted as whole
  and the starving came back ("a tick a little slower").
- **What a link gave belongs to the link, not to the row.** The court-time cache kept Playtomic's
  tenant id on the club row, and the manage page and the directory's import change a row's link and
  keep its cache. So a club moved to another Playtomic club would have had the old id sent for today,
  and the old club's courts shown under its name, for up to 88 minutes (review, 11 October 2026). The
  cache now keeps `linkKey`, and the run uses nothing from a read of another link (`prevForLink`).
  When a cache stores what a read found, store what it read too, and check it before reuse.
- **A cheap read leans on a full one, so test it on a row that has none.** The read of today alone skips
  Playtomic's club page, so it sees no court names, and the merge takes names from the row's offers.
  Every test began from a full read that had written names. On the first read after the deploy no row
  had offers, so the checkout booked the lowest court id and the page named no court (review, 11 October
  2026). Seed the row the way the old code left it, run the cheap read alone, and check the screen's
  answer (`tests/booking-checkout.test.ts`, "a read of today alone over a row with no offers yet").
- **A fetch signal aborts the body too, not only the call.** The court-time frame caught its own
  deadline around `fetch()` alone, so a page whose headers came in time and whose body did not was
  written as a plain failure and lost its cache, while the test of a request that never answers stayed
  green. Catch an abort around every `await` that the signal reaches (`res.text()` included), and test
  a response whose body stalls after the headers (`tests/scrape.test.ts`, "cuts after the headers").
- **A rebuilt Response forgets where it came from.** `new Response(body)` has an empty `url`, so the
  MATCHi reader's check for a redirect to sign in never fired behind the frame, while its own test,
  a stub that set `url`, passed. Test a reader through the frame that production calls it through.
- **A timeout bounds the wait, not the work.** The read of a pasted link stopped its network at four
  seconds, and then parsed the 256 KB it had: one long `<meta` tag took 41 s of CPU, because
  `<meta\b[^>]*>` and an unbounded attribute name backtrack (11 October 2026). A parser of a
  stranger's page finds each end once (`indexOf`) and bounds every repeat; `tests/booking-unfurl.test.ts`
  times four pages built to stall it.
- **A host on an allowlist lends us to whoever holds its zone.** `thepadelsociety.app` went into
  `PLATFORMS`, and the only place the name appeared was the app's Android package id
  (`com.thepadelsociety.app`). A package id is not a domain, and that domain's name servers did not answer. The check reads the host's name, never its
  address, so the zone's holder picks where the server connects. A host joins the list only when the
  platform is shown to hold it.
- **A second read at a later clock is another read.** The bot's "Create match" read the pasted words
  again at the tap, so "Sunday 18:00" pasted at 17:50 and tapped at 18:01 made next Sunday's match, and
  a link its words left incomplete was fetched twice. A button carries what its answer showed
  (`pb:c:<start>`), and the second read uses the answer's clock and refuses another start.
- **A header a test passes by hand is not a header the page reads.** The view counter skipped a
  request with the `RSC` header, and its unit test passed `rsc: true` itself. Next.js deletes `RSC`
  and the other router headers before `headers()` returns (`getHeaders` in
  `next/dist/server/async-storage/request-store.js`), so every 20-second refresh of a live night
  counted a view (11 October 2026). Read a header through the request store a page uses
  (`createRequestStoreForRender` in `tests/group-line.test.ts`), and prove the wiring in the browser:
  `window.next.router.refresh()` is the call AutoRefresh makes. Wait for its response, never for
  `finished()`: Playwright never reports a refresh response as finished, and the check hangs.
- **The browser carried the whole catalogue on every page.** The root layout handed
  `NextIntlClientProvider` every message (146 KB in English, 230 KB in Russian, inline in each page's
  HTML and again in every 20-second refresh) while each page's client components read a few
  namespaces of it. The provider's `messages` left out means "all of it", and nothing measured it.
  Now the layout gives `ROOT_CLIENT_MESSAGES` (nothing) and a page gives its own list through
  `withClientMessages`. A list that falls short shows a key as text ("me.title"), so the list is never
  trusted: `tests/client-messages.test.ts` reads it back from the source and prints the line to paste,
  and the browser suites fail on MISSING_MESSAGE. The provider sits in the page, not the layout: the
  layout does not render again on a client-side navigation, so a list picked there follows the visitor.
  That has a price, and rule 12 says to name it: a Link tap into a wrapped page now carries the page's
  list, where the catalogue never travelled twice (`/me` to a match: en 23 KB -> 71 KB, ru 24 KB ->
  101 KB). The first load of `/me` saves 116 KB (en) and 184 KB (ru), and each 20-second refresh of a
  live match page saves 89 KB (en) and 144 KB (ru), so a session comes out behind only after three Link
  taps into matches in English, or two round trips in Russian, with no refresh between. The numbers
  are in `src/i18n/withClientMessages.tsx`; a measured saving is not a saving on every path.
- **A guard that reads the source has the source's blind spots.** The first walk knew `useTranslations`
  only when imported from next-intl by that name, read only `.ts` and `.tsx`, dropped an `import()`
  of a built path and a local import it could not resolve, and trusted a `DYNAMIC` entry that named
  keys its own template could never build, all without a word. In each case tsc passed, the guard
  passed, and the browser showed a key as text (review, 11 October 2026). Now the hook is known by
  what its symbol resolves to, and each of the others is an error. Every blind spot gets a page in
  `tests/fixtures/client-messages` and a test that names what the guard must say about it; break the
  guard and watch that test go red before trusting it.
- **A missing header is a browser too, and the browser in the suite always sends it.** The next fix
  read `Sec-Fetch-Dest` and counted every request without it as a load. Safari before 16.4 (iOS 15)
  sends no `Sec-Fetch-*`, so its 20-second refresh still counted a view, and headless Chromium could
  never show it. When code branches on a header, write the case where the header is absent, and give
  it its own fallback (here `Accept`: a page load asks for `text/html`, the router's fetch for `*/*`).
- **A key the reader takes is not a key the page passes.** `readCreateLink` read `check=venue,date`,
  and its unit test passed it by hand, but `src/app/page.tsx` copies the address into `prefill` key by
  key and left `check` out, so the form never marked a guessed club or a clashing weekday (found 11
  October 2026). When a reader of the address learns a key, grep the page that hands the address over.
- **The app's own database is not empty.** A route test reaches `getDb()`, the embedded database with
  the demo matches, not `createTestDb()`'s. "Nothing was made" is a count before and after
  (`census` in `tests/book-mail.test.ts`), never `toEqual([])` on `events`.
- **A free tier shared by the whole app is the ceiling of each part of it.** Resend's free plan sends a
  hundred emails a day for everything, so book@'s daily cap is thirty, not the hundred first pencilled
  in: an answer robot at a hundred would have silenced every match notice on a busy day. Before a
  feature sends on its own, find the plan's whole-app ceiling in docs/OPERATING.md.
- **An automatic answer to a From address is a mail to whoever the sender typed there.** book@'s
  first build passed every test and a review still found four ways to send a stranger mail from our
  domain (11 October 2026): the answer repeated the names it read ("Players: Visit claimprize.example"),
  so a forged From made us carry the forger's words; it opened a forwarded button's link, which can
  confirm or cancel on the platform; it had no limit for one recipient, so thirty forged mails were
  thirty answers to one victim; and an Outlook reply quoted the answer, which read as a booking again.
  An auto-answer says only what it read in fixed shapes, opens nothing, counts per recipient, and
  never answers its own words (`tests/book-mail.test.ts`).
- **A key whose value is `undefined` never reaches a server action.** React's reply decoder deletes it
  (`void 0 !== v ? (obj[k] = v) : delete obj[k]` in react-server-dom-webpack's `reviveModel`), so
  `"availabilityUrl" in input` is false on the server. The club's manage form sends
  `v.availabilityUrl || undefined`, so a club that empties its feed or its booking link and saves keeps
  the old one (found 11 October 2026, while a browser check tried to take a feed away; not fixed yet).
  A form that must clear a field sends `null` or `""`, and its test calls the action the way the
  browser encodes it.
- **The browser suites' server has a fake Playtomic, for slugs that start with `e2e-` only.**
  `e2e/fakes/playtomic.mjs` is loaded before Next.js (`--import` in `NODE_OPTIONS`, set by `e2e/run.mjs`)
  and answers the club page and the day's availability; every other request goes to the real fetch. A
  check of the platform's free times, the chips or the checkout link sets a club's booking page to
  `https://playtomic.com/clubs/e2e-<name>`, makes the read due (`cron_scrape_at` to 0 through
  `POST /api/admin/metrics`) and calls `/api/cron/push`. A club with its own feed is never read: the
  feed wins. Nothing opens a checkout; a check reads the link.
- **A server action takes 1 MB, and so does every upload through one.** `serverActions.bodySizeLimit`
  in `next.config.ts` holds every action's body to 1 MB, and a body past it never reaches the action:
  the browser gets an error, and the page says "We could not read it". The screenshot door was briefed
  at "about 1.5 MB" (11 October 2026); the browser now shrinks the picture to 900 KB, and
  `tests/booking-shot.test.ts` fails when the picture and the text together could pass the limit.
  Raising the limit raises it for every action, so a bigger upload gets a route of its own.
- **A refusal is not always a 401.** On 14 October 2026 the owner's new Anthropic key had no
  workspace, and every call answered a 400 that said so in words. `keyRefused` read the status alone,
  so three listening items failed for good and the board stayed as it was. It reads the answer's
  `error.message` now, and `ANTHROPIC_WORKSPACE_ID` names the workspace (`anthropicHeaders`). When
  a check decides "is this our setting or this item?", read the words of the answer as well as its
  status, and write the answer's whole text into the test (`tests/anthropic-workspace.test.ts`).
  Prove it at every call site that passes the words, not at two of six: a review dropped the message
  from four desks one at a time, and the suite stayed green each time. A rule kept twice, once in SQL
  and once in a helper nothing calls, is proven only where it runs, so test the SQL.
- **A rewrite keyed on a shape takes every name of that shape.** The middleware sent every root `.txt`
  name of 8 to 128 characters to the IndexNow key route, so `/llms-full.txt` (nine) answered 404 in
  production while `/llms.txt` (four) worked, and the agents suite asked only for the short one (found
  15 October 2026). A rewrite matches the one value it is for (`indexNowPath`), and a test calls
  `middleware()` itself for a route that sits beside a matcher (`tests/indexnow.test.ts`).
- **A guard that knows two names misses the third.** The rule against a floating `void` write knew
  `bumpMetric` and `reportError`, and seven counters floated beside it as `void count(…)` and
  `void countDiscord()` in four chat clients. A guard names the shape (`FLOATING` in
  `tests/rules.test.ts`), with a table of the forms it must catch and the forms it must pass.
- **A count of what was sent is not a count of what arrived.** Erik asked twice why the players got no
  email, and the board said "30 sent": a failed email or push was a log line, and a Telegram call that
  Telegram refused counted as sent. Count the failure beside the success, in the same function, and
  let the board's row say it (`emails_failed`, `push_failed`, `telegram_failed`).
- **A new kind of entry needs its own tracing key.** `src/instrumentation.ts` is traced as an entry
  named `instrumentation`, which neither `"/"` nor `"/**/*"` matches, and it reaches the database
  through the error store. Its first build carried the 18 MB of PGlite, in a hook that loads in every
  server function; `scripts/check-bundle.mjs` stopped the gate (15 October 2026). Its key in
  `outputFileTracingExcludes` is the entry's name. Ask `next/dist/compiled/picomatch` whether a key
  matches an entry before trusting it.
- **A report that carries the request's path carries whatever the path holds.** The server error hook
  (`src/instrumentation.ts`) gets the request's own path, query string included, and `/p/<token>` is a
  sign-in. Every error row's path goes through `errorPath` (no query, the segment after `p`, `manage`,
  `i`, `join` and `owed` blanked) before the store or the owner's Telegram sees it. A failed query's
  message ends with its values ("params: …"), in the stack's first line too, and its real reason sits
  in `cause`: `describeError` keeps the reason and the query and drops the values. The reason quotes
  the value it refused too (`invalid input syntax for type uuid: "<value>"`), and the first fix kept it,
  under a test named "keeps no value" that asserted the value (review, 15 October 2026). `blankValues`
  blanks every quoted word the query does not name. A test of "no value" searches the row for the value.
- **A hook Next.js calls after the request is not inside the request.** For a route handler (an API
  route, an opengraph image, a QR), Next.js 15.5 calls `onRequestError` from the route template's catch,
  after the request scope closed, and sends the 500 only when the hook returns. `after()` throws there,
  so the report and its Telegram line ran in line, and a 500 waited 3 s for a slow Telegram while a
  page's crash answered in 0.08 s (review, 15 October 2026). `later()` now hands such work to the
  platform's `waitUntil` (`Symbol.for("@next/request-context")`, which Vercel sets and `next start` does
  not), and `tests/instrumentation.test.ts` calls the hook with a Telegram that never answers.
- **A budget counts what it limits.** "Three lines an hour" counted the new rows of the hour, so an error
  back after its fix (an old `first_at`) never counted, and two requests that met one new error at once
  both read "never seen" and both sent (review, 15 October 2026). The budget is a rate row taken before
  each send, and each line is claimed once by the moment that made it due (`alertNewError`).
- **A production build reports one render error twice.** A crash of `/m/<36 dashes>` on `next start`
  gave two server rows: the real message, and the HTML pass's copy that reads "The specific message is
  omitted in production builds". No unit test could show it, because a test calls the hook once. Run
  the build and break a page before trusting a hook that Next.js calls.
- **A page's server actions are part of the page.** The brief for 16 October 2026 moved
  `pushEnabled()` and `vapidPublicKey()` out of `push.ts` so that the match page would not load
  web-push. The build said otherwise: the match page and My matches still started it. A route's entry
  loads every module that the page and its server actions import, and both reach a module that can
  send a push (`notify.ts` behind the match page's join, score and group actions, `feedback/store.ts` on
  My matches). The static import put web-push into 90 of 140 route entries. The list at the end of
  `.next/server/app/<route>/page.js` is what starts; `scripts/check-bundle.mjs` reads it (`ON_USE`), and
  `push.ts` imports web-push on the first send.
- **A shared read moves the moment that the page names.** With React's `cache`, `generateMetadata` can
  read the match before the page takes its `now`, and the notices that the page marks read
  (`lte(notices.createdAt, now)`) would then include a join that the screen never showed. The cached
  read carries the time it began (`eventOnce`'s `readAt`), and the page uses that time as `now`.
- **A form can show in two places.** The same brief tied the venue reads to the condition of the
  player's form on the match page. The organiser's form is in `CreatorPanel`, under another condition,
  so the literal change would have left the organiser's venue picker empty. Grep every use of the
  component before you tie a read to one JSX condition (`editFormsShown`).
- **An order is proven only by rows stored out of order, and seen only by a comparison that keeps
  order.** The test of the one statement wrote the six places in position order, so the read with
  its ORDER BY taken out still gave 1 to 6 on both databases, and the whole gate passed (review, 15
  October 2026). The same change compared its pages before and after with every line sorted first,
  and so called them the same while the activity lines that share one timestamp had changed places.
  Store the fixture out of order (`tests/event-detail.test.ts` writes 6, 2, 5, 1, 4, 3 and fills
  place 1 afterwards), and compare pages as sequences (`difflib`), never as sorted lists or counts.
- **Measure browser code in a browser, on a secure origin.** The device key's second version (30
  October 2026) passed every unit test, and its first run in headless Chromium gave "na" for all
  three hashes: the page came from `page.setContent`, and `crypto.subtle` exists only in a secure
  context (https or localhost). The same run showed the second trap: its first read took 314 ms
  against a limit of 150, because a timer cannot stop a synchronous drawing (a cold WebGL start).
  With the limit's timer already due when the drawing ends, every hash that comes back after it
  loses the race and turns "na", so one slow start would change the key. The fix is
  `SIGNAL_GRACE_MS` and a unit test with a busy drawing; the measurement is a bundle of the module
  (esbuild) on a routed `http://localhost` page, where the first read then took 50 to 75 ms.
  A guard whose test stayed green when broken got a sharper test the same hour (the grace, the
  cookie bound, the count of indistinguishable players): break each guard once before you trust it.
- **A value that depends on the engine or the clock is not a value of the phone.** The same key's
  review found two more. Safari 26 adds noise to canvas, WebGL and offline audio per site and
  session, and every browser on an iPhone is WebKit, so the tests gave each browser of one phone
  its own key; the Chromium suite cannot see this. And a "na" for a test that was merely late put
  the page's load into the key. A late read now sends nothing, and the tap sends the question's own
  values (`hintAnswerValues`). Before a new value goes into a key, ask: is it the same in every
  browser of the phone, at every speed? If it is not, the owner decides, because the owner asked for
  the values: a session turned the tests off on WebKit (`noisyTests`), and the owner answered "On
  everywhere" the same day. So the gate went, and the risk is written down with the way to see it
  (DECIDING rule 40, the report's `?label=iPhone`). A known risk the owner accepts is a sentence in
  the rule and a reading in OPERATING, never a quiet guard in the code.
- **Measure a vision model on a still before tuning it in a video, and test a playing video at the
  phone's pace.** Erik's Rally Finder run (14 November 2026) found one player of four. Three rounds
  of change against a test video kept moving the count between two and three. Then one still, cut
  into squares of five sizes, gave the answer in a minute: the pose model shrinks its input to 224
  pixels, and a player is found when it fills a quarter or more of the square it gets. The video
  rounds also misled for a second reason. This test machine runs the model about eight times slower
  than an iPhone, so the page skipped frames, and players moved out of their close-ups. The page
  takes `window.RF_MIN_RATE` for tests only, so a test plays the video at the pace an iPhone keeps.
- **Send the real thing's evidence home, and its cost with it.** Three fixes of the Rally Finder's
  player finder were built on synthetic videos that passed while Erik's real match failed. The fourth
  change made the page send four still frames by itself (the owner's decision), and one look at them
  named the cause: the pose model cannot see a blurred player or one behind the net, and a person
  detector can. The next run then took 17 minutes on his iPhone, against seconds per frame here: a
  phone's cost of a model is not the test machine's. Each report now carries the time each model took
  on the phone, from the first rally, so the next change is measured, not guessed.
- **A good number on held-out seeds is not a good result: put the output on a sheet and look.** The
  player model scored 99% on its own held-out seeds while its far-end names were close to random, a
  "55-shot rally" was serve practice, and a replay's "shot" was a high five. Each was found on a sheet
  of frames in one look. `scripts/highlights/README.md` has the full list for the highlight reel.

- **A count is not a cost: measure on the machine that sends the bill.** Vercel warned at 75% of the
  active CPU, and three of four function calls were `/mcp`. The first answer to the owner named those
  calls as the waste. One hour of `cpu` lines from production said otherwise: 4.4 ms a call, about a
  tenth of an hour a month, against an hour for the scheduled jobs and a larger part that no route had
  measured. An earlier reading had divided the account's total by the job starts and called the result
  the cost of a start. Where a platform does not show a cost by route, make the route write it down
  (`measured()` in `src/lib/ops/cpu.ts`), and read that before naming a cause.

### Wall clock

Wall clock first, credits second. What actually moved it, measured:

- **One test database per worker, not per file.** Standing up PGlite is the whole cost; emptying it is
  nearly free. 175s → 33s. It needs `isolate: false`, which needs tests to leak no global state — hence
  the env restore in `tests/helpers/setup.ts` (rule 11). One file leaving `GOOGLE_SERVICE_ACCOUNT_JSON`
  behind turned another file red in CI only.
- **Run the suites a change can break**, not all sixteen: `node scripts/suites.mjs --why`. Add a rule
  only when a path proves narrow, never to shorten a run — a wrong "nothing to run" costs a red `main`,
  which costs far more than two minutes.
- **Auto-merge is minutes, not days.** Measured repeatedly: 2.5 to 8 minutes from opening to merged.
  Never plan around "merge rounds", and never ask the owner to merge.
- **Put the long thing in the background and keep working.** A build is ~70s, a full browser run ~110s.
  Write the next file while they run; batch independent tool calls into one message.
- **Do not hand-roll a wait on your own background job.** Backgrounding a command already buys a
  notification when it exits; a loop watching its log is a second, worse copy of that. This rule used
  to say "a condition loop on the thing that actually changes", and that sentence is how
  `until grep -q "^EXIT=" gate.log; do :; done` got written. It went wrong three ways at once, and any
  one of them would have been enough:
  - **`do :; done` is a spin, not a wait.** No `sleep`, so it burned a whole core.
  - **The thing it waited for died.** The container restarted and took the gate with it, so `EXIT=`
    was never written and the loop had no way to end. A wait needs a bound and a line that says it
    gave up — `for i in $(seq 1 60); do …; sleep 20; done; echo "gave up"`.
  - **The harness moved it to the background and that read as "handled".** It is the opposite: a
    foreground command that times out becomes a process nobody is watching, and it is yours from that
    moment. Kill it or finish it before doing anything else.
  It ran for hours while everything else got done, and the only reason it was found is that the owner
  asked why a task was still running. Poll a remote (a branch moving, a check landing) with a bounded
  `sleep` loop; never poll a local job the harness already reports on.
- **Run the fast half while you write; spend the browser suites once.** The gate is ~5m14s on a wide
  change: 64s unit, 79s build, 142s browser. Four full runs in one pull request is four times the cost
  of the one that matters — and the owner noticed before I did. `pnpm exec tsc --noEmit` and the one
  suite you just touched answer in seconds and catch almost everything; run
  `GATE_E2E=auto bash scripts/gate.sh` once, at the end, before the push. The gate is still never
  skipped: a red CI round costs more than every check put together.

- **One validated push beats three speculative ones.** Each push costs a CI cycle, and until the
  `claude/**` rule in `vercel.json`, a stored deployment as well.
- **Kill what you start**, and check at the end of a batch that nothing is left. A forgotten probe
  script held 599 MB for six hours; a spinning wait loop held a core for longer. `pgrep -af` for the
  things this repo starts (`gate.sh`, `vitest`, `next build`, `next start`, `e2e/run.mjs`, and any
  loop you wrote) before calling work finished. Kill by **PID**, never by pattern: `pkill -f
  "next start"` once matched the backgrounding shell's own command line and killed the caller. A second
  time it was `pgrep -f "render.py"` in a loop of `kill`: the gate ran in a shell whose command line held a
  commit message with that file name in it, and the gate died half way. A pattern matches every command line
  that quotes it. Take the PID from the job you started, or match the whole start of the command (`^bash scripts/gate.sh`).
  Finding the PIDs has the same trap: `for p in $(pgrep -f "bash scripts/gate.sh")` listed its own
  shell, whose text holds the pattern, and killed it (exit 144, 24 September 2026). List with a
  pattern the command cannot match, `ps -eo pid,cmd | grep "[g]ate\.sh"`, and never start a long
  job with `&` inside a command: the harness backgrounds it and reports its end; `&` hides it.
- **A SIGTERM to `pnpm` is not a SIGTERM to the server it started.** In a Claude Code cloud session
  `pnpm` is a node shim that starts the real pnpm, which starts `next-server`. `e2e/run.mjs` killed
  only the shim, so `next-server` kept port 3322 after a run, and the next run refused the port
  (12 October 2026). The runner now starts the server in a process group of its own and stops the
  group, also when it is itself stopped from outside. After any run, `ps -eo pid,cmd | grep
  "[n]ext-server"` should list nothing of yours.
- **A worktree inside the repository breaks the build.** A workflow run with worktree isolation left
  three checkouts under `.claude/worktrees/`, each with `node_modules` linked in, and `next build`
  died with `Cannot read properties of undefined (reading 'length')` while typecheck, lint and unit
  passed. `.git/info/exclude` hides them from git and from nothing else. Take the commits out
  (`git merge --squash wf/<branch>`), then `git worktree remove --force` every one, before the gate.
- **Inside a worktree, `pnpm lint` read two configs until `.eslintrc.json` said `"root": true`.** ESLint climbs
  from `.claude/worktrees/<agent>` to the parent checkout's `.eslintrc.json`, finds `@next/next` twice and
  stops with "Plugin "@next/next" was conflicted", so the gate's lint step failed in every worktree while the
  code was clean (25 November 2026). The build only warns about it. `"root": true` stops the climb, and it
  changes nothing in a plain checkout, where the file is the top one anyway.
- **A client component on every page takes its words as props.** `tests/client-messages.test.ts` allows two
  message providers, and a page hands the browser only the namespaces it names, so a translating component
  in the footer would have put "feedback" on fifty lists. The footer's button gets its words from the server
  (`feedbackLabels`), and the form reads them from `labels` (25 November 2026).
- **Inside a worktree, `check-bundle` reports the worktree, not the change.** A build in
  `.claude/worktrees/<agent>` with `node_modules` linked from the parent succeeded, and
  `scripts/check-bundle.mjs` then found the 18 MB test database in all 131 routes, `/me` included,
  which the change never touched (25 September 2026). Next picks the parent as the workspace root
  (two lockfiles), every traced path starts with `../../../node_modules`, and the project-relative
  `**/@electric-sql/pglite/**` in `outputFileTracingExcludes` matches none of them. Read one
  untouched route's `.nft.json` before blaming the change; the real checkout and CI are the judge.
  And never edit `src/` while a build runs: its type check reads the files as they are at that
  second, and a half-made edit fails a build the finished code passes.
- **Ask production through the read-only query door, in one query.** This container cannot open port
  5432 (or 6543) whatever the network policy says; an hour went on proving that on 18 September. The
  Supabase MCP answers, but every `execute_sql` waits for the owner to approve it, and on 23 September
  a dozen small questions became a dozen interruptions: the owner started denying them and called it
  the biggest defect of the day, because a session that waits for approval cannot one-shot anything.
  Ask `GET https://kicksma.sh/api/admin/sql?q=<one select>` with `Authorization: Bearer $CRON_SECRET`
  (docs/OPERATING.md), through `curl -G --data-urlencode`. Put every question in one query — a `with`
  of several counts, or one `json_build_object` — never one request per question. The MCP stays for a
  repair the Migrate workflow cannot make, with the owner's word. A secret works only as `$VAR`: the
  harness refuses a command that writes one to a file or carries one in its text.
- **Do the cheap true thing before the expensive one.** Counting rows in production took one query and
  changed what was worth building next more than an hour of reasoning would have.

### The push and the gate

- **Read `GATE_EXIT=` before the push, in a separate command.** A push chained after the gate in one
  shell line (`... ; git push`) went out on a red gate: the exit line was printed, nobody had read
  it. The gate's log is read first, the push is its own command, every time.
- **A gate proves the tree it started on, so the tree stays still until the gate ends.** On 16 October
  2026 the full gate started beside a review workflow, to quiet the stop hook about an unpushed
  commit. The review's fixes then landed while the gate was in its unit suite, so its result would
  have proved neither version: it was stopped by PID and run again, twenty minutes lost. The order is
  review, fixes, commit, then the gate, once. An unpushed commit while a review runs is the normal
  state, not a reason to start the gate early.
- **A migration number belongs to main, not to the branch that generated it.** Fixed pairs was built
  as 0089 and 0090 on 69c3d3f; while it was being built, main merged its own 0089 and 0090 (the crew's
  Telegram group), and the first full gate ran on a base nobody could merge. Before the full gate, ask
  `git fetch origin main && git log HEAD..origin/main -- drizzle`. When it lists anything, put the
  work on the new main and generate the migration and the reader grants again (both numbers move, and
  the snapshot chain in `drizzle/meta` must follow the new parent), never rename the files by hand.
- **Weigh the functions before the long gate when a busy page gets a new import.** The gate runs the
  unit suite (ten minutes), then the build, then `scripts/check-bundle.mjs`: the match page came out
  25 KB over the 8.0 MB a route may weigh, twelve minutes into the gate. The build for the browser check
  was already there: `node scripts/check-bundle.mjs` on it answers in a second. And moving one import
  did nothing, because the weight was not the page's: read the note above `MAX_ROUTE_BYTES` before
  looking for a culprit in the change.
- **`node --check e2e/<suite>.mjs` before the build.** A suite is one long module: a new block that
  declares `sent` when line 300 already has a `sent` is a syntax error, and the whole suite fails in
  its first second, after a build of 100 seconds. The check answers at once. And a page object a
  block borrows from an earlier block is in the state that block left it in: the "visitor" page had
  been sent to `/ru/film`, so "players" was not on it. Open a new page for a new block.
- **Run the tests that read the source tree before the long gate.** The film card used `text-white` on
  its dark block, and `tests/contrast.test.ts` keeps a list of the files that may: the gate said so after
  ten minutes of the unit suite, and the whole gate ran twice. The tests that read `src` hold the
  project's rules (fixed white, client messages, documents, page names) and answer in 22 seconds:
  `pnpm exec vitest run $(grep -lE "readdirSync|readFileSync" tests/*.test.ts)` (51 files, 95 seconds). Run that line
  after the typecheck, then start the gate. The first version of the line had `readdirSync` alone, and
  `tests/client-messages.test.ts` walks the tree through its own helper: a new client component with
  `errors.${errorLine(...)}` failed the gate after ten minutes for the second time in one day.
- **A browser check waits for the thing it reads, not for a line beside it.** The formats suite
  clicked "Show me in rankings", waited for "You appear in rankings", and read the table. That line
  comes from the button's own state; the table's new row comes with the page refresh, one round trip
  later, and until then the button still says "Working…". It passed here and on one CI run, and failed
  on the next (23 November 2026). After a click that refreshes a page, wait for the element the check
  counts (the row, the button's final name), each with its own `waitFor`.
- **A new button on a page an old suite already clicks needs a name of its own.** A second "Save"
  on the club's manage page made `getByRole("button", { name: "Save" })` match two elements and the
  clubs suite failed on a line the change never touched. Before adding a button, grep the suites
  for the page's existing button names; give the new one its own words ("Save courts"), and make
  the old locator `exact: true` where the new name still contains the old word.
- **A list that repeats what a screen says is a second match for every text locator on it.** The
  inbox on My matches (10 October 2026) wrote "New lesson with Olga" inside a closed `<details>`, and
  the coach suite's `getByText("Lesson with Olga")` counted two: `getByText` is a case-insensitive
  substring, and `count()` counts hidden elements too. The check was right about the lesson row, so it
  is scoped to the row now (`getByTestId("lesson-row")`). Before adding a block that echoes other
  blocks' sentences, grep the suites for `getByText` on that screen.

- **Every browser suite is one visitor to a rate limit.** All twenty-one reach the server from the
  same address, so they share one `newid` bucket and `newIdentitiesPerIpPerDay` is 40. The run had
  crept up on that ceiling for months; adding one player to the coach suite pushed it over, and the
  suite that failed was `viral`, which the change never touched, on a `waitForURL` whose whole error
  was the word "timeout". `e2e/lib.mjs` now gives each suite its own `x-forwarded-for`, which is what
  twenty-one real people look like. Two rules came out of it: a shared counter is shared state, so
  count it like one; and a wait for a navigation also waits for the error that replaced it — watch
  both, or the failure cannot say what it was.
- **A suite tests whatever answers on its port, so a port is a lock.** On 9 October 2026 two gates
  ran on one machine for two checkouts. `e2e/run.mjs` started its server on 3001 and called it up the
  moment `/api/health` answered — and the other checkout's server was already answering there, so a
  suite could test a build it never made and go green or red for somebody else's code. `core.mjs` and
  `passport.mjs` also pinned `localhost:3001` in their patterns, and the gate built for 3001 whatever
  port it then served. Now `run.mjs` refuses a port that is already taken, before it starts anything;
  the suites build their patterns from `BASE`; and the gate builds and serves on `E2E_PORT`. Two gates
  at once: `E2E_PORT=3031 GATE_E2E=auto bash scripts/gate.sh`.
- **A setting a walk switches on stays on for every check after it.** Olga ticked "anyone can book"
  at the first settings save, and forty lines later the assistant walk — which exists to prove that
  booking before the coach accepts is refused — got a 201 and then hung waiting for "Waiting for your
  yes". Nothing was wrong with either half. A browser suite is one long-lived world, so flip a setting
  at the point the walk needs it, never at the first convenient save, and read what the rest of the
  file assumes before you tick a box near the top of it.

- **Never search a whole row for a short value.** A test that proved no device value was stored
  searched the row's JSON for "390" (a screen width), and a fresh uuid, `b0313907-…`, holds "390": the
  gate went red at random on 28 October 2026. Check the row's column names exactly, and search only the
  columns that are not random (ids, keys and hashes can hold any short text).

### Editing that keeps going wrong

- **A test that reads a query plan must run on both databases.** PGlite's `db.execute` answers `{ rows }`
  and postgres-js (CI's real-Postgres run) a bare array, and real Postgres plans from statistics, so a
  fresh table may get a bitmap scan where PGlite showed an index scan. `tests/player-history.test.ts`
  passed the local gate and failed CI: take both shapes, `analyze` the tables first, and accept every
  scan that starts from the index. Prove it on a throwaway Postgres 16 (`/usr/lib/postgresql/16/bin`,
  run as the `postgres` user) with `TEST_DATABASE_URL`, not only on PGlite. Put its data folder in
  `/var/lib/postgresql`, never in the scratchpad: the scratchpad's permissions were reset mid-loop on
  27 November 2026, the server stopped, and 20 of 25 "runs" tested nothing (`ECONNREFUSED`, 28 skipped).
- **A race test with `Promise.all` tests chance on real Postgres.** "Two updates at once" on the crew
  group gave two orders on Postgres 16 (6 of 15 runs the second update made the invite link) and one on
  PGlite; with the start's claim broken it still passed on Postgres. Name each window and force it with
  a hook in the fake (`duringPin` in `tests/telegram-crew.test.ts`): the second update acts inside the
  first one's pin, once with a row read before the claim, once after. Then break the guard on both databases.

- **A time zone set inside a running test is not a time zone.** `process.env.TZ = "Asia/Bangkok"` in a
  `beforeAll` passed the local gate and failed CI's real-Postgres run: a worker thread ignores the
  assignment outright, and a long-lived test process cannot be trusted to honour it either. A test that
  needs the host in another zone starts a child process with `TZ` in its environment
  (`tests/helpers/playtomic-in-zone.ts`) and compares its answer with the one in UTC.

- **Never round-trip `messages/*.json`.** Loading and re-serialising reformats the compact single-line
  blocks and turns a three-key change into fifty-seven changed lines; a hand-rolled comma fix corrupted
  `en.json` once. Use `node scripts/i18n.mjs add <dotted.key> "<en>" "<ru>" "<es>"` — one line per file,
  refuses to overwrite, and proves the three locales still carry the same keys.
- **A section on one line takes its keys by hand, and the loop must not stop there.** `wrap` in
  `messages/*.json` is a single line, so the script refuses (`found no section 'wrap' … written over
  several lines`) and a shell loop chained with `&&` exited before the other keys were added. Add
  such keys with a string insert before that line's closing `},` (json.dumps each value, then
  `json.load` the file to prove it), and run the script's keys after, one command each.
- **Changing an existing string means finding it twice: by name and by section.** `cityOther` lives
  in both `club` and `tournament` in `messages/*.json`, so a line-based edit keyed on the name alone
  hit two keys and the assertion caught it only because it counted the matches. Anchor on the
  section's opening line (`"tournament": {`), then take the first matching key after it, and assert
  the section appears exactly once. `json.loads` the whole file before it touches disk, every time.
- **The script puts a key after the section's last key, even when that key is a nested object.**
  `email.telegramLine` landed inside `email.scoreNudge` because `scoreNudge` closed the `email`
  section, and the script printed `added … (after "cta")` as if all were well. After every add,
  prove where it landed: `node -e 'JSON.parse(...).email.telegramLine'` must not be undefined. Move a
  stray key by string edit (the line out of the nested block, then in under the section's opening
  line), never by round-tripping the file.
- **Under the `i` flag, `\p{Lu}` takes any letter.** The pasted booking's reader asked for a capital
  with `/(\p{Lu}…)/iu` so that "with danny" would not read "danny" as a player, and `/\p{Lu}/iu.test("a")`
  is true: the case-insensitive flag folds a property class too. Check a capital in code, with a
  pattern that has no `i` (`/^\p{Lu}/u.test(piece)`), and let the big pattern find the place only
  (11 October 2026, `src/lib/domain/bookingPaste.ts`).
- **A backslash in a raw `sql` template is one edit away from gone.** `'\\s+'` in the source is `\s+`
  in the query; one script edit wrote `'\s+'`, which a JavaScript template reads as a plain `s`, so
  the same-name match collapsed every letter s instead of the spaces and a test caught it. Use the
  POSIX class (`'[[:space:]]+'`): nothing to escape, nothing to lose.
- **In a select from one table, drizzle writes the columns bare.** `${events.id}` inside a correlated
  subquery in `.select({...})` came out as `"id"`, which the subquery read as the seat's own id, so
  the digest's "filled" step counted no match at all (the unit test caught it). With a join the same
  column is qualified, which is why `reminders.ts` works. Alias the inner table and name the outer
  one by hand: `(select count(*) from ${slots} s where s.event_id = ${events}.id)`. `.toSQL()` shows
  what drizzle actually wrote.
- **A browser suite that hangs prints nothing, so look at the clock of the run.** The gate's browser
  suites need about ten minutes. On 23 November 2026 they were at 37: `telegram.mjs` waited on a browser
  window that never closed (`ctx.close()`), with the server healthy. `ps -eo pid,etime,cmd | grep "node
  e2e/"` names the suite and its age, and the gate's own temp file (`ls -t /tmp/tmp.*`) has its last
  line. `e2e/run.mjs` now stops a suite after eight minutes (`SUITE_LIMIT_MS`) and says so. Stop a hung
  suite by its process number; the runner goes on with the next one.
- **Close a browser context only after its last navigation has landed.** That window was the return from
  Telegram: the suite closed it while the tab was still in the 303 back to the match page and the new
  context's service worker was in its install. Chrome then waited about 500 ms on every close (140 of 140,
  509 ms under load), and on the gate's machine now and then for ever; closed after the landing, it takes 7
  to 51 ms (27 November 2026). A time limit on each
  close (`closeWithin`, 25 November) hid it and moved the wait to `browser.close()`. `waitForLoadState`
  answers for the first document, and `waitForURL` matches it too once `history.replaceState` takes the
  hash away: wait for the `framenavigated` of the document the redirect names (`backOnPage`). To measure
  a close, put `DEBUG=pw:protocol` on one run and read the time between `Target.disposeBrowserContext`
  and its answer.
- **Name a migration when you generate it, and read the file after any move.** A generated
  `0111_burly_paladin.sql` was renamed with `git mv -k … || mv …`. `-k` skips an error in silence and the
  file was untracked, so nothing moved, the `||` never ran, and the lines appended next made a second
  file that held only the three lock statements. `check-migrations.sh` still said "agree". The first
  database test said `relation "match_stats" does not exist`. Use `pnpm db:generate --name <name>`, or a
  plain `mv`, and `ls drizzle | tail` plus `head` of the file before anything else.
- **A `\n` typed in a shell argument is two characters.** `node scripts/i18n.mjs add privacy.x "• one\n• two"`
  wrote a backslash and an n into all three locales, and the page would have shown them. For a message
  with line breaks, pass real line breaks (`$'• one\n• two'`), then count the lines of the parsed value.
- **Look for the name before you write the file.** A new script was written as `scripts/highlights/ball.py`, a
  name that an older script already had, and `rally_shots.sh` calls that older script. The write tool said
  "updated", not "created", and the difference went unread for two hours. `git status` showed `M` where `??` was
  expected: that is the signal. `ls` the name first, and read the status letter after the first write.
- **A line that recurs in a file is not an anchor.** `const t = await getTranslations("coach")` appears
  in both `generateMetadata` and the page; a replace on the first put `locale` in the wrong function
  and the page did not compile. Anchor on a neighbouring line unique to the function (the one after
  `monthRange`), or on two lines together.
- **A backtick inside a template literal ends it.** `src/lib/api/docs.ts` is one long template
  literal, so writing a word in backticks inside it (`` `claimed` ``) closed the string and the
  typecheck failed twice, four hundred lines further down, on a missing semicolon. The file is
  documentation for assistants, not Markdown for a reader: use plain words in it.
- **A check nothing runs is not a check.** `scripts/gen-docs.mjs --check` proves every
  `process.env` the code reads is in `README.md` and `.env.example`, and neither the gate nor CI
  ever called it. It is a gate step now. Before adding a script that verifies something, add the
  line that runs it.
- **A default can make an absent thing look present.** Moving two public names out of the
  deployment and into `config.ts` broke both in the same way. `telegramBotUsername()` returning a
  name instead of null would have put "open the bot" buttons on a deployment with no Telegram, and
  `TELEGRAM_MINIAPP_SLUG` getting a default sent the bot's cards into a Mini App that nobody had
  created — `tests/telegram.test.ts` caught the second one. The rule both break: a public label may
  have a default, but whether the thing exists is a different question. A bot follows from its
  token, so gate the name on `telegramEnabled()`. A Mini App follows from nothing, so it keeps no
  default at all. Before giving a value a default, ask what a caller does when it is missing.
- **A default repeated in eight files is not a default.** `process.env.LISTEN_MODEL || "claude-sonnet-5"`
  is written out in eight files, three with `||` and three with `??`, and the variable is set
  nowhere — so the model the product uses is eight copies of a literal nobody would grep for.
  One reader in `src/lib/config.ts`, and every caller takes it from there.
- **A new `DomainErrorCode` has a second home.** `src/lib/api/http.ts` maps every code to a status and
  is typed `Record<DomainErrorCode, number>`, so adding `already_paid` to the union broke the API until
  the map learned it. Grep `Record<DomainErrorCode` when a code is added.

- **A screen's words can be a unit test now, and they were not before 12 October 2026.** The app's
  tsconfig keeps JSX for Next.js ("preserve"), so vitest could not even parse a `.tsx` file and every
  check of a label waited for a browser suite. `vitest.config.mts` compiles JSX itself, and
  `renderIn(locale, element)` in `tests/helpers/render.ts` renders a component inside the provider a
  page gives it, with the shipped catalogue. Use it for a label, a name or an `aria-label`
  (`tests/court-booked.test.ts`, `tests/roles.test.ts`); a tap still needs the browser.

- **`asAction`'s cookies are the browser's after the answer, the ones it sent included.** A test of "the
  session is untouched" asserted that the answer set no session cookie, and it failed with the code right:
  the request store's mutable cookies start as a copy of the jar (16 October 2026). "Untouched" is the
  cookie equal to the seal the jar sent (`sealPlayerId(p.id, { byName: true })`), "signed in" a different
  seal. And break each half of a compound `if` on its own: removing the "I'm a different Tim" half of the
  unreached question's condition left every test green until a test named that flag.
- **A question and the tap that answers it send the same input through the same steps.** The unreached
  question was worked out for the typed name, and its "That's me" sent the server's first name, which the
  tap looked up in the match and its crew before the list: a crew "Tim" was signed in under a question
  about "Tim Smith" (review, 16 October 2026). One function holds the shared steps (`unreachedOffer`), the
  button carries what was typed and shows the label apart (`thatsMeTapOf`), and a test types the case where
  the two could part. The same holds for a word that promises what a tap does: "they sign in as themselves"
  now asks the tap's own rule for every name it covers (`unreachedSignsIn`).
- **`vi.mock` does not belong in this suite.** Files share a worker and its module cache (`isolate:
  false`), so a mock reaches only the modules that file loads first: when an earlier file already
  loaded `src/actions/shared.ts`, a later `vi.mock("next-intl/server")` changes nothing there, and when
  the mocking file loads it first, the mocked copy stays cached for the files after it (probed with
  two files in one worker, 15 October 2026). The need was an action that makes a record:
  `requirePlayer` reads `getLocale`, which next-intl answers only inside a page Next.js renders, so the
  action returns "generic" under `asAction`. Test what the action decides before that step (a
  refusal, a counter), the record itself in the browser suite (`tests/name-seated.test.ts` says so).
- **A full-page shot of a long page is a strip nobody can read.** The match page at 390 px and 2x is
  5,500 pixels tall, and the line under test is a few of them. Centre the element and take the
  viewport (`view` in `e2e/player-states.mjs` and `e2e/passkeys.mjs`), beside the full-page `shot`.
- **The organiser's page carries names a stranger's never does.** "Tomasz is nowhere in the page" was
  right for a stranger and wrong for the organiser, whose page holds every past player for "Is this
  Tomasz…?" in "Paste the names". Check a leak on the viewer it is about; on the organiser's page,
  check the element.
- **Two branches that change one message string conflict on the whole line, so merge the string, not the
  file.** A privacy text is one JSON line, and both sides of the merge of 28 October 2026 changed three of
  them (a new bullet on one side, a changed bullet on the other). Take the base, ours and theirs of each
  string with `git show <ref>:messages/<l>.json`, split each on its `\n`, merge with
  `git merge-file`, settle what is left by hand, and write the value back into the conflict hunk alone
  with `json.dumps(v, ensure_ascii=False)`. Check first that the dump reproduces an untouched line of the
  file. Then prove the keys: every key that either side added is in the merged file at the same path, in
  three locales, and no change of one side is lost.
- **Anchor on the name, never the line number.** Keys have landed in `coach.home` when they were meant
  for `coach.page` because the insertion point was found by counting.
- **A frozen clock reaches the test database too.** `freezeClock` fakes `Date`, and PGlite reads `Date`
  for Postgres's own timers. A timer armed on the real clock then looked 32 days away, Node turned the
  delay into 1 ms, and three tests in `tests/scrape.test.ts` spun about 40,000 times while they waited.
  The `TimeoutOverflowWarning` sat in every CI log as noise until the owner asked about it on
  11 November 2026. `tests/helpers/setup.ts` caps such a delay, and `tests/long-timers.test.ts` fails
  without the cap. A warning that repeats in a log is a fault until a trace says otherwise:
  `NODE_OPTIONS=--trace-warnings` named the code, and `--reporter=verbose` named the test, in two runs.
- **A route file exports only what Next.js names.** `export const LAB_RUNS_KEEP_DAYS` beside `POST` in
  `src/app/api/lab/run/route.ts` passed typecheck, lint and every unit test, and failed only the
  production build ("does not match the required types of a Next.js Route"). Keep a constant of a
  route unexported, or put it in `src/lib/`; run `pnpm build` before the gate when you add a route.
- **A frozen clock hides which clock stamps a row.** PGlite takes `now()` from the test's frozen
  `Date`, and real Postgres does not. The bot's burst window compared a note's `created_at`, which
  `createFeedback` stamps with the app's `now`, against the database's `now()`: green on the gate,
  red in CI's real-Postgres run (pull request 284). Compare a row's time with the clock that wrote it,
  and make a time-window test move the clock (`vi.setSystemTime`) between its steps; a test that
  never moves the clock passed with the window broken to 0.
- **Fixtures never use "now".** `freezeClock` and a fixed date (rule 11). Two hours went on tests that
  correctly refused a student's reschedule, because the fixture's "now" sat inside the twelve-hour
  cutoff; and on lesson times that landed in the 12:00–15:00 gap between the morning and afternoon
  presets. Write the hour mapping as a comment in the test.
- **A default that was yours stops being yours when the list grows.** The create form filled the venue
  from `venues[0]`, which was the court you last used — until the picker started carrying all 67
  clubs, and `venues[0]` became a club in another province, quietly filled in as your match's venue.
  Whenever a list gains rows from somewhere new, grep for who reads its first element.
- **A shared component carries the promises of the screen it was built for.** `EmailField` said
  "Saved — calendar invite on its way" and offered "Email me when the line-up changes"; `PushToggle`
  said "Remind me 1 hour before each match". All three were true on a match page and false on the
  coach's channel step, where they were reused. When a component moves to a new screen, read every
  string it renders there as that screen's reader, and give it props for the ones that no longer hold.
- **Lead with the thing that is already true.** The calendar section opened with five Google menus,
  and a coach never learned that every lesson already reached their calendar by email. State the
  benefit the reader already has first; fold the extra machinery under the benefit it adds.

- **A screen with names in it is an interface.** Renaming the coach setup steps turned three browser
  suites red — two of them not the coach suite. Grep the step names before renaming one. Placeholders
  count: "or type a club" → "or pick a club" is four words and five red suites, because
  `getByPlaceholder` takes the whole string.

- **A statement with a data-modifying CTE sees one snapshot.** The device hint's save is one
  statement: the upsert, the cap and the counters (28 October 2026). The cap's delete cannot see the row
  that the upsert in the same statement inserts, so a plain "keep the newest three" keeps four: the
  break-guard run of that day showed it. Count the other rows and keep `N - 1` of them
  (`saveDeviceHint` in `src/lib/domain/deviceHints.ts`), and test a fourth key on a player who has three.
- **A column named `key` is hidden only by its table.** `HIDDEN_COLUMNS` in `src/lib/db/readonly.ts`
  hid a column by its name in every table, and `metrics_daily.key` is the name of a metric. The device
  hint's key is `device_hints.key`, an entry with its table (`isHidden(column, table)`). The restore
  of a backup asks the same function, so it replaces that key too.
- **The read-only door answers a refusal without `ok`.** `/api/admin/sql` gives `{ error }` alone when
  Postgres refuses a column, so a browser check of `ok === false` failed on a correct refusal (28
  October 2026). Check `ok !== true` and the words "permission denied".
- **A locator's `name` is a part of the name, in any case.** `getByRole("button", { name: "That's me" })`
  finds "Yes, that's me" too, and ten checks use that string; `coach.mjs` finds any button with `/Yes/`.
  So "Welcome back, Tim?" says "It's me" and "Not me" (28 October 2026). Before a new button gets its
  words, test them against every locator in `e2e/`: each string with a case-blind `includes`, each regex
  with `test`. The new suite then asks for its own buttons with `exact: true`.
- **Every record that a browser suite makes is minutes old.** The device hint's question refuses a
  record made less than seven days ago that shares no earlier match with anybody (the second Tim). The
  first build counted any match that starts before this one, so the suite passed with a match 26 hours
  out, and so did the newcomer who joins two posted matches today (review, 28 October 2026). An earlier
  match has already started. The public API takes a start in the past, and a join stays open for the
  match's length, so `e2e/device-hints.mjs` seats Tim beside Kai in a match that started 20 minutes ago,
  and checks that a browser is asked nothing before that. When a suite needs history, make it happen
  in the past; never let a rule count the future as history so that a suite can pass. The same rule, and
  the rule of one record per key, keep the question away from the Bangkok suites, whose contexts all
  give one key.
- **A key test with changed values tests the values, not the guard.** "European values forget nothing" at
  the sign-out passed with the zone check removed, because the European values make another key, and no
  row held it (28 October 2026). The test now keeps a row of exactly that key by hand, so the zone check
  is the only thing between the row and the delete; break it, and the test goes red.
- **A guard that walks the source names the new door for you.** `tests/legal.test.ts` lists every caller
  of `markSignedInByName`, and "It's me" went red there before the privacy page named it on the
  `km_by_name` line. A new way to sign in by name puts its button's words on that line in three
  languages, and its file in that list.

### A new kind of row in an old table

- **"Another row of this player" must leave out the row in hand.** `confirmInvite` asked for the
  player's place "elsewhere" in the match before it filled a held place, with no `id <> this row`.
  While a held place never carried a record, that row could not match. Once a place kept a past
  player's record (11 October 2026), the record opening its own link found its own place as
  "elsewhere", and the tap freed it for the waiting list. When a row gains a player it never had, grep
  every lookup by that player in the same table and exclude the row in hand (`ne(slots.id, slot.id)`).
- **A row that names a player is not a seat.** A held place with `player_id` set read as "in" on the
  match page (Leave instead of Join), as a payer, as "played" on My matches, and as a "you were
  removed" notice for a place never taken. Every reader that means "took a seat" asks for `joined` or
  `confirmed`, never for a `player_id` that is not null (`tests/held-record.test.ts` breaks each one).
- **A new kind of row reaches every state and every door the old kind did.** The held place that keeps
  a record was built and tested as "invited". The review found it four more ways: declined (the "That's
  me" read counts no declined place, so the record lost its own link), with a phone typed after the
  pick (the WhatsApp JOIN was refused and then seated the number a second time), under a typed name
  (the plain-join guard read it as a placeholder and made a second Danny), and on a fixed-pairs night
  (the partner was held beside a place still nobody's). For a new kind of row, list its states and the
  doors that write or read it (web, WhatsApp, API, fixed pairs), and test the row through each one.
- **The key is whatever production already types, not what the name makes.** The club directory was
  written with `venueSlug(name)` slugs — "warehaus-club" for WAREHAUS.club. Production's eight matches
  and both coaches key on `warehaus`, so every one of those clubs would have got a second page with
  none of its history on it. One query against the live table (`select venue_slug, count(*) from events
  group by 1`) before generating the file would have shown it. Ask the database what the keys are.
- **A new `source` value does not update the queries that predate it.** Sixty-three listed clubs
  instantly became sixty-three claims waiting for the owner's approval, and sixty-three "clubs claimed"
  in the weekly digest, because both queries were written when every row in `clubs` was a claim. When a
  table gains a second kind of row, grep every `from(<table>)` and decide, one by one, which kind each
  query meant.
- **A second kind of row, or a second table? Count the queries that would have to learn.** An hour a
  coach *opens* on one date is the mirror of `coach_blocks`, and a `kind` column there would have been
  one migration smaller. But every query that reads that table means "busy", so each one would have to
  exclude the new kind, correctly, for ever — and a query written next year would not know. A separate
  `coach_openings` costs one more indexed read and cannot corrupt a query that predates it. Add the
  column when the existing queries already want both kinds; add the table when they mean the opposite.

- **A write over a shared row must know how to give it back.** `claimClub` wrote `source: "claim"`
  over the directory's Warehaus row, and the refusal only set `rejected_at`, so one test claim took
  the busiest club off `/clubs`, the city page, the picker and the claim form for five days. Worse,
  `listedClub` ignores refused rows, so a tournament typed "WAREHAUS.club" that afternoon landed on a
  second slug, `warehaus-club`. When a state change hides a row, grep what keys on that row (slug
  lookups, pickers, the import guard) and decide what the undo restores; `relist` in `decideClub`
  restores from `data/clubs.json`, and a test holds it to the import script's own statement.
- **A new status value has two sides, and only one of them checks the status.** `left` closed the web
  door for a player who removes a coach, but the coach's Telegram assistant still recognised the name,
  and `bookLesson` with `byCoach: true` skips the student-status check on purpose — so the coach could
  book a lesson straight back onto the calendar of somebody who had just walked away. When a status says
  "this relationship is over", grep for every place the other side acts, and check each one for the
  branch that trusts the actor instead of the status.
- **A rule that lets new people act is also a rule about what the page fetches.** `open_booking` let a
  stranger book, and `bookLesson` accepted them — but `/c/[handle]` read its free hours behind
  `accepted ? … : []`, four times over, so the new booking block rendered with no times in it and the
  browser suite hung on a day chip that opened nothing. A server component decides what exists before
  a component decides what to draw: when a rule widens who may act, grep the page that renders the
  action for every `status ===` and `accepted ?` and ask each one whether it guards data or a screen.
- **Dropping a name from a list is not the same as refusing it.** The first fix filtered departed
  students out of the assistant's list — and an unmatched name there makes `addStudentByName` create a
  *new player of that name*, so the coach would have booked a ghost while the real player heard nothing.
  Before filtering a name out of any matcher, read what the "no match" branch does. Keeping the row and
  tagging it is usually the smaller, truer change.
- **Derive the state nobody will ever set.** A coach never taps "I have stopped coaching", so a column
  for it would have stayed false forever. `max(lessons.starts_at)` against the coach's own index says
  the same thing, needs no migration, and reverses itself the moment the coach books again. Before
  adding a column for a state, ask which human tap would ever write it. When the honest answer is
  "none", read it from the rows that already move.
- **An escape hatch that names a thing has to collect that thing.** The channel step offered Telegram
  and escaped through a button reading "Email me instead" — which collected no address and simply moved
  on. A coach tapped it, finished setup with no channel of any kind, and two of his student's lessons
  were never mentioned to him. Read every button that promises something, and check that the promise
  is kept by code and not by the label.
- **A gate reads the actor; the rule is usually about somebody else.** The first channel gate asked
  whether the *signed-in person* could be reached, and blocked a manager who runs somebody else's
  bookings and cannot set that coach's channel. Before gating a screen, name whose state the rule is
  about, then check that one — `getCoachForActor` returns the role for exactly this reason.
- **A test that asserts on a wire format is testing the wire format.** An address past the 73-character
  iCalendar fold is split across two lines, so `toContain("mailto:…")` fails on a perfectly good
  invitation. Unfold (or parse) before asserting, the way every client does.
- **A `useState` seeded from a prop is a stale value after the first refresh.** `useState(days[0])`
  held a date that `router.refresh()` had since taken out of `days` — booking the last hour of a day
  removes that day — so both filters came back empty and the screen showed "Free times on" with no day
  after it and no chips at all. Derive on render (`days.includes(picked) ? picked : days[0]`) rather
  than store, wherever the list can change under the choice.
- **`.btn` carries `whitespace-nowrap`, so a long label runs off both edges.** Capping the box with
  `max-w-full` does nothing on its own: the text has to be allowed to wrap first
  (`whitespace-normal py-2 text-left leading-snug`). Read any button whose label is a sentence at
  390px before shipping it.
- **A test fixture goes through the same door the screens do.** `createCoach` takes no prices, so a
  fixture that passed `priceSingle` made a coach with none and the assertions failed against perfectly
  good code. When a factory silently drops a field, the test is lying about the state it set up: build
  the row the way the app builds it (`createCoach` then `updateCoach`), or widen the factory.

- **Help text inside a `<label>` is part of the label's name.** `getByLabel("Name", { exact: true })`
  timed out because the label read "NameAs it goes on the poster.": the hint `<span>` sat inside the
  `<label>` with the input. Put the hint beside the label, not in it (a `<div>` around both), and the
  label names exactly what the reader sees in bold. The fix by regex mangled two files; a form's
  return block is rewritten whole, never patched by pattern.
- **A shuffle must not cross a line the rules drew.** `orderEntrants` shuffled every unseeded pair
  together, so a pair on the waiting list could land in the field and a pair in the field could be
  "out"; the lucky-loser test caught it as a replacement in five matches instead of two. When a list
  has tiers with meaning (the field, then the waiting list), shuffle inside each tier, never across.
- **A read named for one screen is narrower than the next screen thinks.** `orderOfPlay` listed the
  matches with a time, which is what the page wanted; the results file reused it and lost every
  match played before the schedule was made. When a second caller reuses a read, check its `where`
  against what the second caller means, and add the option (`all`) rather than the assumption.
- **A draw shuffles, so a suite picks by state, never by position.** "The first Score button" was a
  pending match in three runs and Cal's finished match in the fourth, whose form has no walkover
  buttons, and the click timed out. Anything generated with a random seed changes order between
  runs: filter the locator on what the step needs (`hasNotText` the finished score, `has` the
  button), and never on `.first()` alone.
- **A controlled input wipes what was typed before React hydrated it.** On the long manage page,
  Playwright filled the courts textarea before hydration; React's first client render set
  `value=""` from state, the button stayed disabled, and the click timed out. A probe on a short
  page passed, which is the tell: the fault is timing, not the selector. A form a person can reach
  before the page is interactive is uncontrolled (`defaultValue` + a ref, read on submit), and a
  suite reloads before it fills a long page.
- **`ls` the folder before naming a new module.** A heredoc to `src/lib/domain/schedule.ts` overwrote
  the existing schedule module (the API's `buildSchedule`) without a word; only `tsc` on another file
  said so. The court scheduler is `courtSchedule.ts`. Before `cat > path`, `ls` the folder or `git
  status` the path; a name that reads right is not a name that is free.
- **A success message the next render replaces is a race, and the test will lose it one run in
  four.** The claim card said "Confirmed" from client state and called `router.refresh()`; the server
  then rendered the same URL with a spent token, which is the "link used" card, and the message was
  gone before Playwright read it. Three green runs, then a timeout. A confirmation the reader should
  keep is the server's to render: navigate to a state the page can rebuild (`?claimed=<id>`), never
  refresh under a message.
- **A server action that sets or deletes a cookie re-renders the page that called it, as
  `revalidatePath` does.** The passkey offer dropped its own `router.refresh()`, then the action's
  `revalidatePath`, and "This phone remembers you now." still vanished: the action deletes its challenge
  cookie, so Next.js sent the page back rendered again in the same answer, now without the card, because
  the record had a passkey (12 October 2026). When a screen must keep a message after a write that
  changes what the server renders, the server keeps the component mounted and passes the new state as a
  prop (`RememberPhone` with `offer` false), rather than leaving it out.
- **A sign-in that leaves the page comes back to a component, and moving the button moves the return.**
  "Sign in with Telegram" goes to Telegram and comes back with the signed fields in the hash, and the
  button's own component reads them on load. When the match page's "Played before?" moved into the
  join form, which opens only on a tap, nothing on the page read the hash, so a player who signed in
  from there came back signed out (12 October 2026, found by reading `e2e/telegram.mjs` before the
  gate). The return is a hook (`useTelegramReturn`), and the page mounts `TelegramReturn` while the
  button is not on screen. Before moving a door, grep how its way back arrives.
- **A view that echoes its input is not a read.** `competitionDraws` returns the category object it
  was handed, so a test that kept the object from `makeDraw` read `drawn` after the final had set
  `done` in the database. When a function takes a row and returns it inside its result, the caller
  reads the row fresh first (`categoriesOf`), the way a page does; the test that passed a stale row
  was wrong, not the function.
- **A typed translator does not travel.** Passing `Awaited<ReturnType<typeof getTranslations>>`
  into a helper made every key "not assignable" and one "excessively deep". Type the helper's `t` as
  `(key: string, values?) => string` and cast once at the top of the server component; the message
  files, not the type, prove the keys.
- **`innerText` carries `text-transform`.** A chip set in capitals by CSS reads "8 PAIRS OF 8" to
  Playwright, so four checks written from the source strings ("8 pairs of 8", "Entries closed") went
  red while the screen was right. Compare lower-cased text, or read `textContent`, whenever the check
  touches a `.chip-*` or anything else the stylesheet capitalises.
- **The header is on every page, so a control added there is on every page a suite searches.** The
  "Bigger text" switch went into the ⋯ menu, and core's `[role="switch"]:not([data-testid="banter-switch"])`
  found it first, hidden in the closed menu, and timed out three screens later. Scope a page-wide
  locator to `main`, and grep `e2e/*.mjs` for the role, not only the name, before adding to the header.
- **A colour named after itself does not turn with the theme.** `bg-white` was the card in thirty-four
  files and `text-white` the words on every ink fill, so the dark set alone gave white boxes on navy
  and white words on light grey. Use the tokens (`bg-card`, `text-on-ink`, `text-night` on lime);
  `tests/contrast.test.ts` counts the white that is left and names the file of a new one.
- **The suite map reads the `e2e/` directory, so the suite file comes before the rule.** A rule for
  the tournament paths printed "no suite" until `e2e/tournament.mjs` existed, because `ALL` is the
  directory listing and a rule's suites are filtered against it. Write the suite, then ask
  `node scripts/suites.mjs --files … --why`, and read its answer, never assume it.
- **A migration lands in production when its pull request merges, through the Migrate workflow, and
  never by hand.** 0053 was once applied through the Supabase MCP while the browser suite ran; since
  the workflow (AGENTS.md rule 7), a migration applied by hand is one the workflow then skips, so the
  two disagree about what production holds. After the merge, read what the migration made back
  through `/api/admin/sql` (a column, a row, a job: `select jobname, schedule from cron.job` for 0101)
  before writing "applied". The door cannot read `drizzle.__drizzle_migrations`: it answers
  "permission denied for schema drizzle" (15 October 2026), and `tests/readonly.test.ts` uses that
  very refusal as its example. This line used to send sessions to it.

- **A "hidden" element in a Playwright timeout is often a crushed one.** `locator resolved to hidden
  <div …>500 THB · not paid</div>` — the element was there and on screen, but a row built for one
  button now carried three, the text column collapsed to zero width, and Playwright counts zero-size
  as hidden. Read the call log's "resolved to hidden" line as "look at the layout", not "the data is
  missing": the crash screenshot showed the fault at once.

- **Take the screenshot, then take it again.** The overflow above was fixed twice: the first fix
  looked right in the code and still ran off the screen, and only the second picture proved it. For
  anything visual, the picture is the check — `SHOTS=<dir> E2E_ONLY=<suite> pnpm e2e`, and remember
  `pnpm e2e` uses the build already on disk, so rebuild first.

### What the walks keep finding

- **"No match" is a query over every column that points at a player, never a look at one table.**
  I told the owner jakob2, jakob3, JAkob7, Jakob8 and Mike Movenpick had no match and could go. Each
  had a seat and up to ten rows in `tournament_matches`: names Jakob gave in his tournament of 4
  September. The generated query (`playerReferences`, the same list a merge moves) said so in one
  read. Ask it before saying a row is empty.
- **A walk runs on a local build, never on production.** The five walks of 21 September signed up as
  their characters on kicksma.sh and left 25 player rows behind, two of them owners of saved clubs.
  They then counted as players: "48 players, 42 without a channel" went to the owner when the truth
  was about 17 people. The harness in the scratchpad (`serve.mjs`, `h.mjs`) serves a local build with
  the browser suites' settings; a walk that must see production reads it and writes nothing.
- **A list that links to sixty-six pages is sixty-six checks, and I made one.** Tier 2 put the
  listed clubs on `/clubs` and in the sitemap, and I proved it live by opening
  `/v/destination-padel-club`. That club has a match. The page's guard wanted a venue board, and a
  board exists only once somebody plays there, so the other **sixty-three of sixty-six answered 404**
  — every one of them linked from `/clubs` and named in the sitemap. One query
  (`select count(*) from clubs c left join (select venue_slug, count(*) from events group by 1) e
  on e.venue_slug = c.slug where e.venue_slug is null`) would have found it in a second. When a
  change makes many pages, open the one with the least behind it, not the first one in the list.
- **The owner's standing order outranks the safe-looking design.** The migrate workflow was built
  with a required reviewer, so every migration would stop and wait for Cath's tap. She had already
  written the opposite: one shot means she is not involved until it is finished. The approval she
  actually gives is the conversation where the migration is designed and the merge that carries it;
  a third click after the merge is ceremony, not safety. Before adding a human gate, check whether
  the human already answered somewhere earlier in the pipeline.
- **A check inserted into a form is a navigation out of it.** Four suite checks went red because a
  new block landed between `check("Listed publicly")` and the `Save` that would have stored it: the
  `goto` threw away the tick, the time zone and everything typed after. The failures named the API,
  the city list and the MCP server — three places that had nothing to do with the change. Before
  putting a check in the middle of a walk, find the save it sits before. If the check needs the
  state saved, save it first and say in a comment why that save is there.
- **The notice a person needs is worth nothing behind a door they open once.** The "your card is
  missing what players choose on" card shipped with Tier 1 and lived only in `/coach/settings`.
  Weeks later both live coaches were listed with all four gaps and neither had ever seen it. When a
  screen exists to change somebody's behaviour, put it where that person already stands, and ask the
  database afterwards whether anybody acted.
- **A screen that makes something a person owns must hand it to them.** The americano generator
  builds a correct schedule — seven rounds, every pair partnering once — and then offers Print,
  Shuffle again, and a bridge to a live match. There is no link, the URL never changes, and closing
  the tab loses the work. Whenever a screen produces something the person made, ask what they hold
  when they close the tab; "they can print it" is an answer for one person in ten.
- **A refused role is still a role until a query says so.** `rolesFor` read `clubs.claimed_by` and
  nothing else, so a club manager whose claim was refused kept the club door in the header for ever,
  and it led to a page that said "Not approved". Navigation is a role and belongs in `rolesFor`;
  the record belongs on `/me`, where "Not approved" is information rather than a door. When a status
  ends a relationship, grep for every list that still names the person.
- **A dead end that names a developer's channel is a dead end.** "Write to us in GitHub Discussions"
  was the whole next step for a refused club manager. They have no account there and no reason to
  make one. The note that reaches the owner is already a page on this site: point at that.
- **To test what the edge decides, send the edge's headers.** The country and city branches read
  `x-vercel-ip-country` and `x-vercel-ip-city`, which no local run sets, so the branch had no test
  until the browser suite passed them in `extraHTTPHeaders` on a context of its own. Give the branch
  its own context; putting the header on the shared `iphone` makes every other suite a visitor from
  that country.
- **The empty state is the product, before there is a product.** Every club on Kicksmash is in
  Thailand or Singapore and every coach is in Phuket, so a reader in Kuala Lumpur, Berlin, Madrid or
  Moscow met two city headings, two founding chips and a search that found nothing. The model was
  already world-wide — sixty-one countries, clubs grouped by country in the reader's language, a
  bucket for coaches elsewhere. What was missing was one sentence naming their country. Check the
  screens of a person the data does not reach yet: they see the product's real scope, not its plan.

### Two ways a change hangs or bloats

- **A query on the pool inside a transaction waits forever.** `updateEvent` opens a transaction with
  `for update`; a lookup added inside it ran on `db`, asked for a second connection, and the whole call
  sat there until vitest timed it out at 30 s. On PGlite there is one connection, so it deadlocks every
  time. Resolve what the write needs *before* `db.transaction(...)` opens, and pass the value in.
- **`domain/clubs.ts` is not a leaf.** It imports the search-engine ping, which reaches the sitemap, the
  listening desk, the Discord bot and `notify`. Importing it from `domain/events.ts` pulled all of that
  into every client component that touches a score, and the production build failed with a webpack
  error whose only clue was the import trace. A helper that every write path needs belongs in a leaf
  module (`domain/venueBoard.ts` holds `venueSlugFor` for exactly this reason). Read the import trace
  from the bottom up: the last line is the innocent screen, the first is what dragged the world in.

### The feedback desk

- **A web-form note reaches its player through the player's own channels.** A note from the in-app
  form carries only a `player_id`, and for a while "shipped" on such a note told nobody: Erik's two
  notes were fixed and he never heard. `deliverToPerson` now tries the player's Telegram, then their
  email, then a push to their device. That is like `channelFor`, without WhatsApp, and it sends the
  email whatever `email_notifications` says, because the answer is to the player's own note. Only a
  player with none of the three gets `no_channel`; then close the note honestly and tell the owner the person was not told,
  rather than reporting that they were.
- **A rule that closes one door should close every door with the same name.** The sixty-day rule took
  a quiet coach off a student's screen and left them in the public directory, the club page's coach
  list, the sitemap and the level verifiers. Three of those are "somebody chooses a coach here" and got
  the rule; the sitemap (the page still opens) and the verifiers (somebody who saw you play can still
  say so) deliberately did not. When a rule lands in one query, grep the others that list the same
  rows and decide each one on what the reader is choosing, not on whether it is convenient.
- **Read the desk when the owner asks "any feedback?"** The assessor can run out of budget and leave
  notes at "acknowledged" with no proposal; the owner's Telegram then carries only "no analysis". One
  query on `feedback` since yesterday is the whole answer, and it also shows what the tester actually
  did (`lessons` since yesterday), which is worth more than the notes.

### Screens the owner's tester tripped on

- **A size class loses to the bare `btn` utility.** `btn` is an `@utility`, and `btn-sm` lives in
  `@layer components`, so on `class="btn btn-sm"` the utility wins: the WhatsApp and Telegram links of
  every "small" share grid were full size. In the narrow personal-link box at 390 px their icons shrank
  to nothing while the labels still fit (6 November 2026). The shot showed it; the class list read
  right. A button that takes a size goes through a component class (`btn-ghost`, `btn-brand`), never
  the bare `btn`. `e2e/core.mjs` measures the icon and the label in that box.
- **Dim the text, never the row.** A paused student's row was `opacity-60` end to end, and the one
  button on it that undoes the pause looked disabled — Erik asked whether it was. The same fault sat
  on a no-show lesson row the moment it gained an undo button. Whatever is dimmed to say "inactive"
  must not contain the control that makes it active again: put the opacity on the text block.
- **A destructive tap gets an undo on the row, not a confirm on every tap.** A confirm on "No-show"
  would tax every real no-show to protect the accidental one; "They came after all" beside the status
  costs only the coach who needs it. Grep for status-setting buttons with no way back before shipping
  one, and put the way back where the tap was.
- **A title the reader cannot act on is not a title.** "Who runs your lessons with you" was read twice
  by the owner and once by the tester, and neither knew what it was for. Open a section with the
  question it answers ("Does someone else take your bookings?"), fold it shut until it applies, and
  make the lead say who the person is and what they can do.
- **A "More" toggle over a list is where things go to be forgotten.** The three other screens and the
  student link sat under it, and the tester disliked the layout without being able to say why: a
  toggle that reveals a list is a menu, and a menu is not a screen. Three doors are three buttons; the
  link that used to hide there now lives where a student is added.
- **One prompt() handler per suite, with an answer you can set.** `page.on("dialog", d => d.accept())`
  answers every prompt with an empty string, so a test of "change the amount" would have set it to
  zero and passed the wrong way. A second `once("dialog")` listener races the first and throws. Give
  the helper one mutable answer (`promptText.value = "550"`) and pass it on `prompt` dialogs only.

- **A package that pays for a lesson leaves `amount` null, not zero.** `pkg ? 0 : priceFor()` plus
  a fee made every package lesson carry `amount: 0`, which is a debt of nothing on every screen that
  lists debts. Null means "nothing to owe"; zero means "was priced, now free" (a comp). Keep the two
  apart in the one place that writes them, and test the null.
- **A prop name is a namespace.** `offers` already meant waitlist offers on the student's screen, and
  `offers` for packages collided with it in both the component and the page. Grep the props of the
  component and the consts of its page before naming a new one; `packages` cost nothing.
- **The truncating span must not hold the figure.** "Mon, Sep 21 10:00 · 800 THB" truncated to the
  date at 390px because the amount sat inside the same `truncate` span as the label, behind two
  buttons. Put the label in the span that truncates and the figure in a `shrink-0` beside it.
- **A width rule cannot know the font or the language.** The header hid the word Kicksmash under
  380 px when one role door stood outside, and at 390 px "🎾 Мой ассистент" still left the word 90 px of
  the 91 it needs, so Russian read "Kicksma…" (review, 12 October 2026). The brand is one line high now,
  and it wraps and clips: a word with no room beside the mark goes to a line nobody sees. A check of
  "whole or gone" asks where the word sits, not only its `display` (`e2e/coach.mjs`).
- **A badge that takes width is one more item in the row.** The bell sat on the corner of My matches
  for a player, and beside the coach's door as a chip of its own. There it cut the brand, and its
  number read as a count for the assistant. Pin a badge (absolute) to the thing it counts, and test
  every arrangement of the header, not only the plain player's (`tests/roles.test.ts`).
- **A same-page hash link remounts nothing.** The bell's `/me#inbox` opened the inbox from every page
  but My matches. There the tap only scrolled: the inbox's open-on-mount effect never ran again, and
  Next's navigation fires no `hashchange`. A control that opens something on its own page opens it in
  its click (`InboxBell`), and the suite taps it there, not only reads its `href`.
- **One question on three doors is one component, its answer included.** The create form showed the
  answer to "Is this Alex…?" with "Change"; "Paste the names" let the question vanish, so a mis-tap on
  Yes attached a record with no sign. Share the answer row (`PastAnswered`) with the question.

- **"0/0 suites passed" is not a pass.** `E2E_ONLY=coach.mjs` matched no suite, the runner exited 0,
  and a grep for `✗` found nothing — so a real failure in the coach suite was read as "passes on its
  own, the gate's run was a race". The suite name is `coach`, no extension. Quote the `N/N checks
  passed` and `1/1 suites passed` lines, never the exit code; a zero on the left is a run of nothing.
- **A control that hides on phones needs its own opener in the suite.** The language toggle became
  one pill on a phone, and three suites that clicked `ru` by role on an iPhone viewport hung on a
  hidden button and said only "timeout". `switchLang` in `e2e/lib.mjs` taps the pill first; use it,
  and give the next collapsing control the same kind of helper in the same change.
- **A fold that takes controls off a screen takes them out of every suite that taps them.** The redesign
  of 9 November 2026 put the create form's court, length, level and "Tournament" under "More options",
  and My matches' settings under one "Settings" line. A control inside a closed `<details>` or an unopened
  fold is not there for `getByRole` or a click, so twelve suites would have timed out with a bare
  "timeout". `openMore`, `openSettings` and `openOtherShares` in `e2e/lib.mjs` open each fold once; grep
  the suites for every control the fold takes (`grep -n "level-chip\|length-choice\|Centre court"`) and
  call the opener before the first tap. A count (`locator.count()`, a CSS locator) still sees a closed
  fold's content, so a check that counts passes either way: open the fold where the check means "on
  the screen". And a list that opens under a field covers the button right under it: the venue list
  covered "Create" once the court moved away, so on the create form it takes its own room.
- **`scripts/i18n.mjs add` needs the section to exist.** `email.claimCode.subject` failed with "has no
  section" and, under `set -e`, took the rest of the script with it: the edits after that line never
  ran. A new nested section (`email.claimCode`) is written by hand in all three files first; then the
  script adds keys under it. Check what the script printed before trusting the edits after it.
- **A check that pins a heading's whole text breaks when the heading gains a part.** The venue
  picker's heading became "Thailand · Phuket" once a claim carried a country, and a check on
  `"Phuket"` exact went red. Match the part the check is about (`/(^|· )Phuket$/`), not the line.
- **A check on `.first()` proves the first row only.** The fixed "Join this match" sent the form of the
  first open row, and the suite typed in the first row, so it passed while a name typed in the second
  row opened a second, empty form in the first and joined nobody (review, 15 October 2026). A control
  that hands off to one of several rows hands off to the one the person opened (`requestJoin` asks each
  spot's state), and the suite types in the second row.
- **A browser API newer than the oldest phone we serve is a dead tap there.** `requestSubmit` arrived in
  Safari 16; an iPhone 6s, 7 or first SE stops at iOS 15, and the tap threw before it did anything.
  Headless Chromium cannot show it. Send a form by a click on its own submit button (`sendForm`), and
  `tests/rules.test.ts` fails on a `requestSubmit` call in `src/`.
- **An inline block keeps its longest word whole and is one line to a clamp.** "Keep 'Court 3' whole"
  made every part an `inline-block`, so a club name of one long word was cut with no ellipsis and the
  share page scrolled sideways, while the comment said a wide part "still wraps inside itself"
  (review, 15 October 2026). Only a short part is a block, capped with `max-w-full`; a long one stays
  words (`KeepTogether`). Test a layout rule with the longest value the field takes, not the usual one.
- **Chromium moves the page when something grows above what the reader looks at; Safari does not.**
  The join put "Stay updated" into the hero while the line-up held Chromium's scroll anchor, so an
  Android phone scrolled 310 px with it and the card ended above the screen; every check passed,
  because each one counted the card or read its words, and an iPhone walk could not show it (Safari
  has no scroll anchoring). The share page already had `[overflow-anchor:none]`; the match page did not
  (15 October 2026). When an action adds the thing the person must see above where they stand, check
  its box on the screen after the action (`e2e/core.mjs`, headless Chromium anchors), not its count.
  And check it where the page has scrolled: at the top Chromium anchors nothing, so the same check after
  a join from the fixed bar alone passed with the bug in; after the form's own Join, which scrolls, it
  failed at -232 px, as on the phone. And check it at the worst place, not the first: that fix held for
  Bo in the second seat, while from the third seat on and on the waiting list the form sat lower, the
  card went into the hero above the screen on every phone, and from the sixth joiner of a night it was
  wholly gone (review, 15 October 2026). A card that mounts above the screen now scrolls itself into
  view (`StayUpdated`), only when it mounts on a live page (`useSyncExternalStore`'s server snapshot is
  the one a hydrating render reads), so a reload never moves the page; `e2e/core.mjs` checks every seat
  and the waiting list.
- **Closing one door is not keeping a rule.** "Send it again" refused a session by name, and the commit
  title said the card "never mails the link from a session by name". Leave and Join then sent the same
  invitation to the same typed address, and every later notice carried the link (review, 15 October
  2026; ROADMAP.md, "Open, small", item 7). Before a title says "never", grep every send that reaches
  the address (`sendCalendarInvite`, every `ctx` with a recipient) and name which ones the change closes.
  The same review found the twin of the fixed card on the invitation page (`CalendarEmail`) still saying
  "Calendar invite sent": grep for the other components that render the same sentence.
- **"The person saw it" is bounded by the moment the page read.** Opening a match page marks its notices
  read in `after()`, seconds after the reads, and the first version marked a notice of a join made in
  between, which the screen never showed (review, 15 October 2026). The page takes `now` before its
  first read, and the update takes only rows made by then (`lte(notices.createdAt, now)`).
- **A `<form>` sends itself when Go (Enter) is pressed in any one-line field.** The create form had no
  key handling, so Go on the name or the venue made a match on the default day and time, which nobody
  had looked at: 14 of the 27 matches of the 60 days to 15 October 2026 started exactly at it. A form
  whose defaults are guesses moves on to the next field on Enter (`enterMovesOn`), and a field that
  answers Enter itself calls `preventDefault` first. `e2e/core.mjs` presses Enter and counts the server
  actions sent.
- **A field that answers Go itself answers only when the answer changes something.** The venue field
  took Go with its list open as a pick, and the list opens on focus. A returning organiser's own club is
  filled in, so Go there picked the club the field already held, kept the focus, and "next" took two
  presses on the most common returning path (review, 15 October 2026). The check pressed Go on a typed
  part of a name only. A pick that would change nothing is no pick (`venueGo`), and the suite presses
  Go on the filled-in club too.
- **A closed `<details>` keeps its fields laid out in Chrome, and `focus()` on one does nothing.**
  Chrome hides a closed fold's content with `content-visibility`, so `getClientRects()` still gave the
  email field of "Played before?" a box, Go "moved" to it, and the focus stayed on the name (15 October
  2026). The probe that broke another guard showed it: the name check failed with "focus on INPUT".
  Ask `checkVisibility()` where the browser has it, and check `document.activeElement` after `focus()`.

### The bot as buttons

- **Telegram swaps a photo for a photo, never text for a photo.** `editMessageMedia` refuses a text
  message, so the score nudge could not become the result card until it was sent as a picture. A
  message that may one day carry a picture must be born as one; keep a text fallback for a picture
  Telegram cannot fetch, and mark which is which (`telegram_cards.rendered` is null for text), so the
  close edits each the way it can. A tap under a picture edits the caption: `editMessageText` refuses
  that too.
- **A reply to a prompt is read before the score reader.** `plainScore` takes any reply to a bot
  message that looks like a score, and "22:30" typed as the time for a lesson looked like one, so the
  tap flow's typed step came back as `score_how`. Anything that reads a reply to one of our prompts
  runs first, gated on the prompt's own trailer, before the general readers see the message.
- **64 bytes is the whole budget of a button.** A uuid is 36; three of them do not fit. Pack ids to
  22 url-safe characters (`packId`), dates to six digits, times to epoch minutes, and read them back
  by shape. The state of a flow lives in the button, never in a table, so a coach who taps a week-old
  message still lands somewhere sensible.
- **A new button is a row in `e2e/controls.mjs` before it is anything else.** The controls suite
  posts every prefix the source emits and fails on one it does not know, which is how twenty-six new
  tap prefixes were caught in the first gate rather than by a coach whose button did nothing. Write
  the row (a packed id is 22 "A"s) the moment the prefix is typed.
- **Today may be over where the coach is.** A test that tapped the first day button got an empty
  time picker at 22:00 Bangkok, because "today" had no hours left. Pick the day after tomorrow in a
  test, and in the product show the day even when it is empty, with the way to type a time under it.

### Documents rot within hours

Ship the document change in the same pull request as the code. Twice in one day `ROADMAP.md` and
`AGENTS.md` described screens that had changed that morning, and the roadmap listed shipped work as
upcoming. If a change makes a sentence in `ROADMAP.md`, `docs/VISION.md`, `README.md`, `AGENTS.md` or
`docs/OPERATING.md` untrue, fixing that sentence is part of the change, not follow-up.

A rule in `docs/DECIDING.md` rots the same way. Rule 16 said the score nudge goes "exactly once per
match" and declined "a second nudge" for eleven days after the morning nudge shipped; the rule a
reviewer would quote said the opposite of what the cron did. When a change contradicts a rule, the
rule changes in the same pull request, with the owner's words that moved it.
