# Operating Kicksmash without staff

What the daily session does each morning besides feedback and errors, and the few things
an outside job must post because the app cannot know them. Everything here uses the
operator endpoints with the deployment credential; no secret travels.

## When a note arrives

The note is the trigger. The person gets the instant thank-you; the owner gets one Telegram
message per real note with the verdict the rules give, what would change, the size, a timeline
estimate (made without reading the code, and saying so), what it needs and a recommendation
(`src/lib/feedback/propose.ts`, kept in the note's `assessment` under a `proposed <date>:` prefix).
The owner answers in a Claude session: "build <id8>" or "skip <id8>". The session then reads the
note (`GET /api/admin/feedback?status=acknowledged`), builds it through the pipeline below, and
records the outcome with `POST /api/admin/feedback` (`shipped` with a thank-you that names the
change, or `declined` with the rule, kindly; a question that needed only an answer is `declined` with
the verdict `answered`, which the Sunday digest does not count as a refusal). A shipped note also takes
`publicSummary`: one line for `/built`, the public page of ideas that became the app, in our words and
never the note's own, because a note can be crude, a joke or malicious. Beside it `/built` shows the
first name of the player who asked (the owner's decision, 23 September 2026), taken from their name
on Kicksmash when the note ships; `publicName: ""` hides it for a test user or a name unfit for a
public page, and `publicName: "Erik"` sets it. The same call with only `{ id, publicSummary }` or
`{ id, publicName }` changes the line of a note shipped before. Nothing is built from a
note without the owner's word.

## When an error appears

A production error the store has never seen is one line to the owner at once (`recordAndAlert` in
`src/lib/alerts.ts`), and so is one that comes back after it was marked fixed; repeats, client errors
and storms stay quiet. Each new error or return is one line, also when two requests meet it at once,
and three lines in one clock hour (UTC) at most, every kind counted (`ERROR_ALERTS`, a rate row
`rl:error_alerts` taken before the send; since 15 October 2026). So a crash loop is one line. An error that no code caught on the
server (a page that fails to render, a route, an action outside `run()`) reaches the store through
`onRequestError` in `src/instrumentation.ts` since 15 October 2026, as a `server` row with its own
message and stack. Before that it came only as the browser's report, with the message Next.js shows a
browser, and a client row never alerts. The report and its line never hold the answer: a page's go
through `after()`, and a route handler's, which Next.js reports after its request scope closed, through
the platform's `waitUntil` (`later` in `src/lib/later.ts`). A self-hosted `next start` has no such
context, so there a route handler's 500 still waits for its report. Next.js's redirect and `notFound()` write nothing, and nor
does the copy of a server component's error that the HTML pass meets with Next.js's "The specific
message is omitted" sentence (the real error came under the same digest). Every row keeps its path
without the query string, and with the segment after `/p/`, `/manage/`, `/i/`, `/join/` and `/owed/`
written as `:secret` (`errorPath`). A failed query keeps the database's reason and the query, never
its values: not the `params`, and not the value the reason quotes either (`blankValues`: `invalid input
syntax for type uuid: "…"`), so many refused values are one row. So a token never reaches the store or the owner's Telegram. The owner says "fix errors" in a
session; the session reads `GET /api/admin/errors`, fixes through the pipeline, and records
`POST /api/admin/errors { fingerprint, note }`. Outages reach the owner from the uptime probe
directly. There is no daily loop and no three-hourly wake-up since 11 September.

## The service board

1. `GET /api/admin/services`: any row with `state: "alert"` is work now, in this order: `pg_cron`
   (jobs not running), `uptime` (site down), `backup` (nightly export missing), `anthropic` (near
   the cap), `resend_*`, `vercel_analytics`, `supabase_db`. A row at `warn` is a line in a report.
   The two Resend rows, Web Push and Telegram say "N failed today" and turn `warn` for any failed
   send that day (`emails_failed`, `push_failed`, `telegram_failed`; since 15 October 2026). A
   Telegram call Telegram refused still counts in `telegram_sent` too, as every answered call does.
   The `uptime` row's probe runs when GitHub runs it: the workflow asks for every ten minutes, and the
   100 scheduled runs to 15 October 2026 came a median of 301 minutes apart, once 585.
2. The owner is told once per service per month by the hourly job when a row crosses 85% or
   turns red; a session does not repeat the message. It fixes what it can and says so in the
   pull request.

## Once a week (Monday)

- Read the domain's expiry from Porkbun with the keys in the environment
  (`POST https://api.porkbun.com/api/json/v3/domain/listAll` with `apikey` and `secretapikey`),
  take `expireDate` for `kicksma.sh`, and post it as epoch seconds:
  `POST /api/admin/metrics { "key": "domain_expires_at", "value": <seconds> }`.
  The board turns yellow at 60 days and red at 30; auto-renew is on at Porkbun, the card is the owner's.
- After a change to the bot's commands, `GET /api/telegram/setup` with the operator credential
  re-registers the menu and the webhook.

## When a service needs a key the app does not have

- `ANTHROPIC_ADMIN_KEY` (an Admin API key from the console) turns the Anthropic row from
  "estimated" into "billed". `ANTHROPIC_MONTHLY_CAP_USD` mirrors the cap set in the console
  (default 20). Both live in Vercel's environment, never in the repository.
- A refused `ANTHROPIC_API_KEY` (a 401, a 403, or a key with no workspace: below) turns the Anthropic row red. The owner gets one
  alert for it each month, with its own line and no spending-cap text (`svc_alert_anthropic_key_<month>`).
  Set a new key in Vercel's environment and redeploy. The first call the new key gets accepted puts
  back to `new` the listening items that the refused key failed and that are still inside the 7-day
  window (`restoreRefusedItems` in `src/lib/ops/anthropic.ts`). The hourly step then drafts them
  oldest first, ten a run, outside the day's forty drafts (`draftRequeued` in
  `src/lib/listen/tick.ts`). The same catch-up takes every new item posted before the newest refusal
  in the window. So the posts that came in while the key was refused get a draft too. It drafts an
  item only while the item has more than one hour left. So the sooner the key works, the more items
  get a draft. The 176 items of October 2026 expire from 12 October 09:00 UTC to 18 October 01:00
  UTC. The catch-up counts its calls and tokens apart (`listen_requeued_calls`, `listen_requeued_in`,
  `listen_requeued_out`), and the owner's monthly cap still holds it. No hand correction in the
  database is needed. "Add screenshot" comes back within five minutes after the first accepted call
  of any feature. The hourly run makes such a call only when a new listening item or a Discord
  question waits and the day's forty drafts have room. The forty counts the failed calls of every
  feature, so a long refusal can use them all. Then the button waits for an accepted call of another
  feature, or for a new UTC day and a new item. When an item waits and the forty has room, a run of
  the hourly job by hand makes the call at once.
- A key with no workspace is a refused key too. The Messages API answers it with a 400: "This API
  key is not scoped to a workspace, so this request must include the anthropic-workspace-id header
  …". `keyRefused` reads that message beside the status. So the run stops, the items stay `new`, and
  the row turns red with the same alert. Its line names both fixes: a new `ANTHROPIC_API_KEY`, or
  `ANTHROPIC_WORKSPACE_ID` when the key has no workspace. The owner chose the second on 15 October
  2026 and kept the key. The id is in the Claude Console, under Settings, then Workspaces, and starts
  with `wrkspc_`. Set it in Vercel's environment and redeploy. Every Messages API call then sends it
  as the `anthropic-workspace-id` header (`anthropicHeaders` in `src/lib/ops/anthropic.ts`). With the
  variable unset, the calls send the three headers they always sent. The cost report reads the Admin
  API with the admin key and sends no workspace. On 14 October 2026 the code still read the status
  alone, so this answer failed listening items as ordinary failures. The SQL of `restoreRefusedItems`
  matches the answer's words too, in any case (`NO_WORKSPACE_PHRASES`). So the first accepted call
  puts those items back, as it does for a dead key's items. The dead key's last refusal (12:00:01 UTC on 14
  October) is newer than any accepted call, so that first call meets the condition.
- Anything else the owner pastes in chat goes to Vercel's environment through the API, then
  the session redeploys by merging or, when nothing changed in code, leaves it for the next deploy.

## Ceilings we live under (free plans)

Vercel Hobby: 100 GB bandwidth, 1M invocations, one cron a day (pg_cron runs the rest), and
**10 GB of function storage** — the one that is not per month. Every deployment keeps its own copy
of every function it built, so the meter is (what one deployment weighs) x (how many are kept), and
it only ever goes up until deployments are deleted. It reached 75% on 14 September 2026 with a few
dozen deployments, because each one carried 18 MB of PGlite it could never run. Two levers, in this
order: what a function weighs (`outputFileTracingExcludes`/`Includes` in `next.config.ts` -- check
the numbers, not the config: `.next/server/**/*.nft.json` lists what each route really traces), and
how many deployments exist. 356 were built in the first eleven days, 234 of them previews of an
agent's branch that nobody opened, so `vercel.json` now sets `git.deploymentEnabled` to false for
`claude/**`. `main` still deploys to production on merge, and the three required checks are GitHub
Actions and never depended on Vercel. Deployments already built stay until they are deleted:
`DELETE /v13/deployments/{id}` with `VERCEL_TOKEN`, keeping the live production one and a couple of
rollback targets.
**100 deployments a day, for the whole Vercel team, not for one project.** On 25 September 2026 the
merge of the clubs change was refused ("Deployment rate limited — retry in 24 hours", the Vercel
status on the commit), and production kept the code from the merge before it. Another project on
the same team, `cathnivore`, had built 98 previews of its `build` and `ci-status` branches in the
day. Vercel does not retry a refused deployment: the next push to `main` after a slot comes free
deploys everything merged since. The Migrate workflow is GitHub Actions, so a migration still lands
on merge while the code waits: one more reason every migration stays additive. The first sign is
the commit status, not the site: read it (`GET /repos/…/commits/<sha>/status`) when a deploy poll
finds no deployment.
Vercel Web Analytics: 50,000 events a month on Hobby, and every project on the Vercel account
shares them. Past the allowance there is a three-day grace period, then Vercel stops recording until
the next billing cycle. Hobby is never billed for it, and nothing else changes. Source: Vercel's own
page, `vercel.com/docs/analytics/limits-and-pricing` (updated 25 August 2026, read on 24 September
2026). Until that day the board assumed 2,500. The board's number is our own estimate: page renders
counted on the server, crawlers left out, while Vercel counts page views in the browser. It stood at
2,022 on 24 September, which is 4% of the allowance.
Vercel Hobby functions also count time: 4 hours of active CPU and 360 GB-hours of provisioned memory a
month (Vercel's Hobby figures as read on 10 October 2026; the usage page has the live numbers). A
function that waits on the network counts against the memory, not the CPU, for every second it waits.
**The scheduled jobs and the 4 hours of active CPU (7 November 2026).** Kicksmash used about 6 to 7
minutes of active CPU a day, about 3.3 to 3.5 hours a month, 95% of what the whole account used. The
scheduled jobs made nearly all of it: 457 starts a day (288 push, 144 calendar sync, 24 hourly, and
Vercel's own daily call), about 0.85 s of active CPU a start on average. Players used very little.
The owner answered "A and B, go ahead" (DECIDING rule 35 for A; "The push job asks first", below, for
B). What one start costs, measured on the build machine on 7 November 2026 against a real Postgres 16
in another process (`process.cpuUsage()` and `/proc/<pid>/stat`, the median of five runs after one
warm-up; scripts outside the repository):

| What | CPU, this machine |
|---|---|
| One push tick with nothing due, in a warm process (the route's own functions, the reader not due) | 9 ms |
| The same, as `GET /api/cron/push` on `next start`, warm (40 calls, the average) | 11 to 13 ms |
| The first call of a fresh `next start`, from its launch to the end of that tick | 2.1 to 2.4 s, 1.9 to 2.1 s of it after the server listens |
| A court-reader run over the test fixtures: one Playtomic club, full read (4 requests) | 9 ms |
| The same club, today alone (1 request) | 9 ms |
| Eleven Playtomic clubs, each a full read (the first run after 06:00) | 37 ms |
| Eleven clubs, today alone | 24 ms |
| Eleven clubs an hour later: three full reads and eight of today | 29 ms |

So the work of a tick is a few milliseconds, and a start that loads the code is about two seconds.
The average of 0.85 s a start fits a mix of warm and cold starts. That is why the two changes cut
starts, not work. These numbers do not measure a cold start on Vercel itself, the network waits (which
count against the memory, not the CPU), TLS to the platforms and to Supabase, or the hourly and
calendar jobs. Read Vercel's usage page a week after the change to know the real figure.

**What the routes measured on Vercel itself (21 November 2026).** Vercel wrote that the account had used
75% of the 4 hours. The free plan does not say which route used them: the observability query answers
402 ("Observability Plus is required"), and `GET /v2/usage?type=requests` with `VERCEL_TOKEN` gives the
invocations and the GB-hours of each day, not the active CPU. So the routes that run with no person
behind them measure themselves: `measured()` in `src/lib/ops/cpu.ts` writes one `cpu` line a call to
the runtime log (`cpu_ms`, `wall_ms`, the age of the process, and `boot_cpu_ms` for a young process),
and `/mcp` writes a `mcp_call` line that names its caller. The log keeps one hour on the free plan.
One hour of those lines, 05:15 to 06:13 UTC, with the Playtomic reader at rest after a block:

| Route | Calls in the hour | Active CPU in the hour | Of that, cold starts |
|---|---|---|---|
| `/api/cron/sync` | 6 | 1.5 s | 2 starts, 0.96 s |
| `/api/cron/push` | 3 (the gate let 3 of 12 ticks through) | 2.3 s | 2 starts, 1.0 s |
| `/api/cron/hourly` | 1 | 1.2 s | 1 start, 0.45 s |
| `POST /mcp` | about 150 | about 0.7 s (4.4 ms a call, 26 calls read) | none: the process was 68 minutes old |

- **A cold start on Vercel costs about 0.5 s of CPU, not 2 s.** The 2 s of 7 November was a build
  machine with `next start`. The jobs start cold at :00 and :30, when two or three of them arrive in
  the same second, and stay warm between.
- **A count is not a cost.** `/mcp` takes about 3,300 calls a day, three of every four function calls
  of the account, and nearly all come from monitors of public MCP directories (one of them every two
  minutes). They cost about 16 s of CPU a day, about 0.13 hours a month. The three jobs cost about
  2 minutes a day, about 1 hour a month. The 7 November reading above gave the jobs 95% of the CPU by
  a division of the account's total by the number of job starts; it did not know of the `/mcp` calls,
  and nothing had measured a route.
- **The measured routes explain about a third of what Vercel counted** (about 6 minutes a day over
  the last 30 days). The rest is not measured yet. The likely parts: the other projects of the
  account (the next point), the Playtomic reader until its block on 18 November (1,660 requests a
  day), the pages, the work a route hands to `after()`, and what the runtime itself uses. A public
  page is rendered for each request, so each page costs a function call and about 20 ms and more of
  CPU. Measure the pages before the next change that is meant to save CPU.
- **The 4 hours are the account's, and the page counts the last 30 days.** The owner's Usage page on
  21 November: 3 h 12 min of 4 h, "last 30 days", so no day of reset: each day the oldest day leaves
  the sum. The invocations of the account went from about 4,300 a day to between 8,000 and 19,000 on
  ten days from 28 October to 15 November. The first reading called those days crawlers on Kicksmash,
  from a share of 98% that `GET /v2/usage` gave for one day. The Usage page's chart by project showed
  the second project of the account on exactly those days. Read a share over the whole period, by
  project, before a day is given a cause. A heavy day on any project of the account can pause all.
Since 28 October 2026 a signed-in browser adds one invocation in 30 days for its new year
(`POST /api/me/session?do=renew`, no read), a browser whose record is gone one in its life (`?do=dead`),
and the "Remember me on this phone" card one a day for a browser that sees it (`passkey_shown`). At 1,000
active browsers that is under 35,000 a month, 3.5% of the 1M.
A device hint (DECIDING rule 40, the owner's decision of 28 October 2026) costs one statement after
the answer of a join or a sign-in: the upsert, the cap of three, the read of a collision down
`device_hints_key_idx` and the two counters, together. My matches adds one read of three rows at most
down `device_hints_player_idx`, and the hourly job one delete of 500 rows at most. "Sign out on this
browser" adds one delete of one row at most, down `device_hints_player_key_idx`, only when its request
carries values that make a key; its counter shares the one upsert of `signout`. The question
"Welcome back, Tim?" adds one `exists` of one row at most to the match page, only for a browser that
knows nobody on a match still to come, down `device_hints_player_idx` over the places the page read.
Only where that finds a row does the browser send its values. Part 1 keeps a key at nearly every join
from a browser outside Europe, so in Phuket nearly every match still to come has a remembered player,
and the read nearly always finds one. Count on this: the first anonymous view of such a match in each
tab adds one server-action invocation, with about five statements (the two rate upserts, the match,
the candidates and the "That's me" read) and a counter after the answer. That is up to about twice
the invocations of anonymous match views; a European browser, a signed-in viewer, a second view in
the same tab and a match nobody is remembered on add none. One match takes 100 a day at most. If the
invocations come near the 1M ceiling, set `DEVICE_HINTS=save`: the question and its call stop, and
the keys stay. The table holds three rows a player at most, about 150 bytes each.
The key's second version (30 October 2026, DECIDING rule 40) adds no request, no statement and no
row: the new values ride in the act's own request, about 250 bytes more. It costs time in the
browser instead. Before the act's request goes, the browser draws a small picture, a small WebGL
triangle, and renders a short sound offline, once a page. The read waits for them 150 ms at most from
its start (`SIGNAL_BUDGET_MS`). A test still running then makes the whole read null, and that act
sends no values: it keeps no key, and the question is not asked. A drawing cannot be stopped,
so when the drawings alone take longer, the read waits 25 ms more (`SIGNAL_GRACE_MS`). Headless
Chromium on the build machine took 50 to 75 ms for the first read in a page and 1 ms for the next
(30 October 2026; again 57 to 64 ms after the review); a phone has not been measured. Every
platform runs the tests, the iPhone, the iPad and Safari too (the owner's "On everywhere", DECIDING
rule 40), so a read on an iPhone waits for them as well; no real iPhone has been measured. A
European browser runs none of it. No counter sees a late
read: it sends nothing, so the server never hears of it.
Supabase: 500 MB database, 5 GB egress a month. On 15 October 2026 the database used 32 MB
(`pg_database_size`), and its largest relation was pg_cron's run log at 7.27 MB, which a weekly job
now keeps to 14 to 21 days ("Cron jobs", below). Resend: 3,000 emails a month, 100 a day (book@ may
spend thirty of them a day, so up to 900 a month: "book@kicksma.sh", below).
Anthropic: the owner's cap (booking screenshots may use twenty calls a day of it: "A booking
screenshot", below). Tavily: 1,000 credits a month. Telegram: 30 messages a second,
20 a minute per group. A crew's own Telegram group (DECIDING rule 31) sends every message to the
webhook, because an admin bot receives them all. Each message is one invocation. The bot drops it
before any database read, unless it is a command, a reply, a link or one of the bot's words. The
bot's words include "in", "out", "who's in …?" and "times?". Such a word costs one read of the chat's row by its
key, because only that row says whether the bot reads the group. A busy group of 200 messages
a day is 6,000 invocations a month, so 160 such groups would spend the whole 1M. `tg_groups_managed`
is the hourly count of the groups the bot reads now; `tg_groups_started` counts starts a day. A group
where the bot is an admin without the opt-in, or after /quiet, sends every message too, and nothing
counts it: no column records the bot's admin rights. There, such a word also costs that one read, and
then the bot does nothing. The update from Telegram does not say whether the group opted in. Discord: 50 requests a second. WhatsApp: 250 unique numbers a day at the
unverified tier — and the definition is the whole of it, because Meta counts only numbers messaged
*outside* an open 24-hour window, so only templates to people who have gone quiet spend that limit.
Counted is not the same as free. A message a player sends us costs nothing. A message we send back
inside the window is a service message: Meta's pricing page (checked 12 October 2026) gives the first
1,000 service messages a month for each business number free, then US$0.0113 each for a Thai (+66)
number. Utility templates are charged (below). Until 12 October 2026 this page said, from Meta's page
for non-template messages (read on 10 October 2026), that every reply was charged from 1 October 2026
and that Meta's own pages gave no free tier; the live pricing page gives the free 1,000. One reseller,
360dialog, reports no delivery for an account with no payment method on file; Meta's page does not
say so, so it is not a fact to plan on. A WhatsApp join costs us one reply (the seat with the
line-up), or two when a ranged match asks the level first; each later tap costs one more. The
channel is off on this deployment (no `WHATSAPP_TOKEN`), so
today it costs nothing at all. GitHub Actions: free on a public repository.

## WhatsApp templates: what they cost

A player whose channel is WhatsApp (a number that wrote to us, no Telegram) hears about a match
through four message templates in `data/whatsapp-templates.json`: a change, a free spot, the score
ask and the result card. Outside the 24-hour window a person opens by writing to us, WhatsApp
delivers nothing else.

- **What Meta charges.** Since 1 July 2025 Meta charges per delivered template, by category and by
  the recipient's country (Thailand is in "Rest of Asia Pacific"). A marketing template is charged in
  every window, and Meta's pricing page (checked 12 October 2026) says that utility templates are
  charged. A utility template inside an open window was free until 30 September 2026. Whether it is
  charged there since 1 October 2026 is not confirmed: this page said so only because it read every
  reply in the window as charged, and Meta's live page does not say that. Read Meta's page again
  before planning on either answer. A plain reply in the window is a service message, and the
  first 1,000 of those a month are free (the WhatsApp line under "Ceilings we live under" above).
  All four of ours are utility, and the code does not track the window, so plan on every template
  costing one utility message. Read the price per message on Meta's rate card; this page does
  not copy it.
- **Meta may change the category.** Meta reads each template and can move a utility template to
  marketing when the text looks like promotion. A free spot is the likeliest one. After approval, and
  now and then, run `node scripts/whatsapp-templates.mjs --list`: the last column is the category
  Meta gave. A template that shows `MARKETING` costs money in every window; rewrite its text as a
  plain notice and create it again, or set the cap lower.
- **The daily cap is the cost guard.** `WHATSAPP_TEMPLATES_PER_DAY` (50 when unset) is the most
  templates the app sends in one UTC day; `0` switches them off. The count is `whatsapp_templates` in
  `metrics_daily` (only messages Meta took); a refusal at the cap bumps `whatsapp_templates_capped`.
  At the cap, or when Meta refuses a template, the notice goes by email, then push, as it did before
  WhatsApp. One free spot sends ten WhatsApp messages at most (`REFILL_WHATSAPP_MAX`).
- **How many per match.** For one WhatsApp player in a match: one per change that reaches them (the
  line-up complete or open again, a new time, a cancellation), two score asks at most (the evening
  and the next morning, only while no score exists), and one result card, once ever. A free spot
  adds at most ten, to people outside the match.
- **Creating the templates.** `node scripts/whatsapp-templates.mjs --create` shows what it would send;
  `--create --yes` sends each template and language Meta does not hold yet (`WHATSAPP_WABA_ID`,
  `WHATSAPP_TOKEN`; `--base` if the address is not `https://kicksma.sh`). The result card's picture
  header needs a sample picture: `--header-handle <h>`, or `--sample <png> --app-id <id>` to upload
  one, or create that template by hand in WhatsApp Manager. A template Meta already holds is left
  alone: a change to an approved text is a new review, done in WhatsApp Manager.

## Finding the jar: the counters for a player who signs in again

The owner, 10 October 2026: "you have to basically log in each and every time you click a link from
within the whatsapp group." A link in a WhatsApp group opens the phone's default browser, and each
browser keeps its own cookies (Safari, Chrome, an app's own browser, the iPhone's home-screen icon).
Which of these makes the second record is a question for the numbers, so these day counters in
`metrics_daily` answer it. None holds a name, an address or a token. Read them through
`/api/admin/sql` in one query, for example `select key, sum(value) from metrics_daily where day >=
current_date - 28 and (key like 'newid_%' or key like 'signin_%' or key like 'merge_%' or key like
'join_src_%' or key like 'passkey_%' or key like 'thats_me_%' or key like 'join_name_%' or key = 'email_proved_by_name' or key like 'held_by_name%'
or key like 'held_row%' or key like 'hold_pick%' or key like 'view_known_%' or key like 'view_anon_%' or key like 'session_%' or key = 'signout' or key like 'hint%') group by 1 order by 1`.
A page render's counters go in one statement after the answer: the layout's `pageviews`, the match
page's view counters and `card_views` share one upsert through `countAfter` (`src/lib/countLater.ts`,
over `bumpMetrics` in `src/lib/domain/metrics.ts`; `tests/rules.test.ts` holds every page to it). A
sign-in's counters (`signin_<way>`, `signin_ua_<class>` and its extras) go in one statement through
`countSignIn`. A merge count (`mergesLater`), an action's own counters (for example `signout`,
`passkey_*` and the join counters) and the cron counters stay in statements of their own (since
28 October 2026).

- **Where a player came from.** `join_src_wa` and `newid_src_wa`: a join, and a record made from a
  name, that started from a WhatsApp share link. Every WhatsApp button that carries a match link
  tags it `?s=wa` (`tagForWhatsapp` in `src/lib/share.ts`, and "Tell the group"); the match page
  keeps the tag for a day in the `ks_src` cookie. The other tags the app writes count the same way
  (`ig`, `poster`, `card`, `moment`, `series`, `gen`, `tg`, `story`, `link`, `share`: `MATCH_SOURCES` in
  `src/lib/source.ts`); any other word somebody typed after `?s=` counts as `other`, so no counter
  ever carries a word a person chose (a name, say), for `join_src_` as for `newid_src_`. The
  WhatsApp bot counts `newid_name_here` too, for a new number whose profile name is already in the
  match.
- **Which browser made the record.** `newid_ua_<class>`, one per record made from a name alone
  (`requirePlayer`), with the class from the user agent (`browserClass` in
  `src/lib/domain/browserClass.ts`): `ios_safari`, `ios_chrome`, `ios_other`, `ios_webview` (the
  iPhone's home-screen icon, or an app's own view that names no app: the two look the same),
  `android_chrome`, `android_samsung`, `android_webview`, `android_other`, `app_whatsapp`,
  `app_telegram`, `app_instagram`, `app_facebook`, `app_line`, `desktop`, `other`. An iPad says
  "Macintosh" and counts as `desktop`.
- **A name that was already there.** `newid_name_here`: the new record took a name already in the
  match it joined, held spots included. Most of these are somebody who has played before, in a
  browser that does not know them.
- **How a browser signed in.** `signin_thats_me` ("That's me", DECIDING rule 34), with
  `signin_thats_me_fold` when it folded the browser's own new record into the old one;
  `signin_held_link` (the personal link of a held place that keeps a past player's record, in a
  browser that knew nobody, marked by name; `held_link_refused` counts such a tap the limits turned
  down, the owner's decision of 11 October 2026);
  `signin_held_row` ("I'm Danny" on the row of a held place that keeps a past player's record, in a
  browser that knew nobody: signed in by name and the place taken in one request, DECIDING rule 34,
  6 November 2026; `held_row_refused` counts such a tap that the place step turned down after the rule
  said yes; a tap that the rule turns down counts `thats_me_refused`);
  `signin_restore` (a lost cookie brought back from the restore seal that the browser kept; since
  11 October 2026 only the seal, never a bare player id); `signin_personal_link`;
  `signin_email_code`; `signin_telegram` (the login widget) and `signin_telegram_miniapp`;
  `signin_passkey` (Face ID or a fingerprint, DECIDING rule 39), with `signin_passkey_fold` when it
  folded the new record the browser had made into the passkey's own, and `signin_passkey_autofill`
  when the player picked the passkey above the keyboard in their own name field, not on the button
  (the owner, 28 October 2026; below, "The passkey in the name field"). `passkey_saved` counts a phone
  that saved one ("Remember me on this phone"), and `passkey_refused` any save or sign-in the server
  turned down (an unknown passkey, a deleted record, a signature or a challenge that did not check
  out). Each `signin_*` counts only when the cookie changes to another record; a link to a browser already signed in
  counts nothing. `thats_me_refused` counts a "That's me" the rule turned down. "That's me" takes
  at most 20 taps a day from one address (`thatsMePerIpPerDay`, raised from 10 for a club's Wi-Fi)
  and 3 sign-ins a day into one record from anywhere (`thatsMePerRecordPerDay`). Every counter
  here is written after the answer (`later`), never in the path a person waits on.
- **Two records that were one person.** `merge_<door>`: the records folded into another record that
  day, by the door that found them (`MERGE_DOORS` in `src/lib/domain/signins.ts`; since 12 October
  2026). `merge_operator` (the operator's `POST /api/admin/merge-players`), `merge_email_code` (a code
  from an address folds every record of that address), `merge_same_name` (at that proof, or a
  Telegram or WhatsApp link, the same-name rows nobody can reach), `merge_same_name_claim` ("These are
  mine"), `merge_claim` (a competition partner's claim link), `merge_thats_me` ("That's me" folds the
  browser's own new record), `merge_held_link` (a held place's link folds a tournament's placeholder),
  `merge_telegram` and `merge_whatsapp` (an account or a number another record held), and
  `merge_passkey` (a sign-in by passkey folds the new record its browser made, DECIDING rule 39). Many merges at
  one door say where duplicates come from. Each is written after the answer, as the sign-in counters.
- **A held place taken by name.** `held_by_name`: somebody took the place the organiser held for
  their name from the plain match link, from its row with one tap or from the typed name with two
  (DECIDING rule 34, 11 October 2026 and 6 November 2026), or a chat
  account of that name joined and took it (the Telegram ✅ or "+1", Discord, LINE, the WhatsApp JOIN;
  12 October 2026). `held_by_name_refused`: a web tap the rule turned down. Both web taps share the
  address's 20 a day with "That's me". A browser that knew nobody also counts its new record under `newid_ua_*`; it is not a
  sign-in, so no `signin_*` counter moves. `held_row_by_name`: the part of `held_by_name` that came
  from the row's "I'm Danny". `held_row_doors`: a held row showed a record's own doors, read at the tap.
- **Several past players at once.** `hold_picks`: one request of several "Played with you" picks that
  held one place or more. A request that held nothing is not counted, and a second request for the
  names that found no place counts again. `hold_picked`: the places those requests made (the owner's
  decision A, 6 November 2026). A picked place keeps its past player's record, so `held_row_by_name`
  counts almost none of them. A player takes a picked place in one of four ways:
  - In a browser that knows nobody: with `signin_held_row`.
  - In a browser that knows nobody: with `held_row_doors`, then a proof (`signin_email_code`,
    `signin_passkey` or `signin_telegram`), then a join.
  - In a browser that knows the player: with a join (`join_src_wa` or `join_src_link`).
  - With `signin_thats_me`, when the player's browser made a new record.

  Compare `hold_picked` with `signin_held_row` plus `held_row_doors` plus the `join_src_wa` and
  `join_src_link` joins. When `hold_picked` is high and that sum is low, players do not take their
  places from the one message. The message's link carries `?s=wa` or `?s=link`, so `view_src_*` counts
  the arrivals as for every match link.
- **The places "Play again" holds.** `play_again_held`: one for each place that a "Play again" tap held
  in the next game for a player of the last match (DECIDING rule 37, the owner's report of 9 November
  2026). The places count against `reservesPerOrganizerPerDay` too. A player takes such a place in the
  same four ways as a picked place, so compare `play_again_held` with the same sum as `hold_picked`.
- **A typed name that is already in the match.** `join_name_seated`: a web join from a browser that
  knew nobody typed the name of a record seated or waiting in the match, and the page asked "Danny is
  in this match. Sign in as Danny?" (DECIDING rule 34, the owner's decision of 15 October 2026).
  `join_name_different`: "I'm a different Danny" beside such a record. The yes is counted where it
  signs in (`signin_thats_me`, `signin_passkey`, `signin_email_code`). Many `join_name_seated` with few
  sign-ins: the question does not land. Since 16 October 2026 the question shows only the record's own
  doors (the owner's decision D4), so a sign-in there is that record's own.
- **A name on the organiser's unreached list.** `join_name_unreached`: a web join from a browser that
  knew nobody typed a name of the organiser's past partners that Kicksmash cannot reach ("Kicksmash
  can't reach Tim"), and the page asked "Played before as Tim? Sign in as Tim." before it made a second
  Tim (DECIDING rule 34, the owner's decision of 16 October 2026, D6). `thats_me_unreached`: "That's me"
  signed such a browser in as that record; it counts in `signin_thats_me` too.
- **An address from a session by name.** `email_proved_by_name`: a session that came in by name proved
  an address with the 6-digit code it was sent, and is a full session from then on (DECIDING rule 34,
  the owner's decision of 16 October 2026, D3). The address is saved only then; before it, a save sends
  the code and keeps nothing, so nothing counts.
- **"Stay updated" after a join.** `stay_asked`: a web join (`joinAction`, a seat, a waiting place, or
  since 16 October 2026 a join request that waits for the organiser, D5) by a player with no channel, so
  the match page shows the card asking for WhatsApp, Telegram or email.
  `stay_linked_email`: a player the card asked saved an address on the card itself, and email now
  reaches them (for a session by name, once the code proved the address); a save on the invitation page, in the match page's email row or on My matches is not
  counted (since a review of 15 October 2026). `stay_linked_telegram` and `stay_linked_whatsapp`: the
  card's chat tap linked the account or number. Each is one upsert for each join, save or link, after
  the answer, never for a view of the page (since 15 October 2026 for the first two). The three
  `stay_linked_*` together against `stay_asked` say whether the card works. Read the ratio as an upper
  bound: `stay_asked` counts only the plain web join, and a player who came in by an invitation link, a
  held place or "Be their partner" meets the card later on the match page, so that player's answer
  counts in `stay_linked_*` with no ask before it.
- **Which phone opens a match, and whether its browser knows the player.** `view_known_<class>` and
  `view_anon_<class>`: a full load (`isFullPageLoad`) of a match page that has not started and is not
  called off, by a phone, with a signed-in player (`known`) or none (`anon`); every viewer counts,
  seated or not, the organiser too (`phoneViewCounter` in `src/lib/source.ts`; the owner's questions of
  28 October 2026). The class is one of five words (`phoneClass` in `src/lib/domain/browserClass.ts`):
  `ios_safari`, `ios_chrome`, `android_chrome`, `android_samsung`, and `other` for every other phone
  browser, an app's own view and the home-screen icon. A computer, an iPad that says "Macintosh", a
  link preview and a refresh count nothing. A high `view_anon_ios_chrome` against
  `view_known_ios_chrome`: that browser forgets players, or the link opens it for players who live in
  another one.
- **The browser of every sign-in.** `signin_ua_<class>`: once for each sign-in, beside its
  `signin_<way>` (and its `_fold`), in the same five words, a computer as `other` (`countSignIn`, which
  takes the user agent the door read before the answer; since 28 October 2026).
- **A cookie whose record is gone.** `session_dead`: a browser sent a session cookie with a good
  signature for a record that no longer exists, or for an account that was deleted ("Deleted player").
  A record goes in two ways: a merge folds it into another, or the daily clean-up removes a disposable
  record (a name with no match and no way to reach it, `src/lib/domain/disposable.ts`) while the browser
  that made it still holds its cookie. Nothing measured yet which way is more common. The root layout
  sees it, the page's script asks `POST /api/me/session?do=dead`, and the route ends the cookie and
  counts it, so a browser counts once, not once a page (since 28 October 2026). One read of that
  record, only for such a browser.
- **A year after the last visit.** `session_renewed`: a full sign-in got its new year (the owner,
  28 October 2026: a sign-in lasts one year after the last visit). At most once in 30 days for each
  browser (`RENEW_EVERY_DAYS`), from the day `km_has_id` carries; the layout reads the cookies and the
  page's script asks `POST /api/me/session?do=renew`. No read. A sign-in by name is never renewed, and
  its restore seal carries its end, so it ends a year after it began.
- **Not you?** `signout`: "Sign out on this browser" in the header's ⋯ menu or on My matches. The
  browser keeps `km_signed_out`, the moment, and every restore seal or manage cookie it held from before
  opens nothing (`predatesSignOut`). The push row of that browser goes in the same request.
  `hint_signout`, in the same statement as `signout`: the sign-out also took this browser's device key
  off the record it left (DECIDING, "A phone is never shared"; one delete, only when the request carried
  values that make a key, so never in a European zone). It counts two cases that the numbers cannot tell
  apart: a wrong sign-in by name undone on the holder's own phone (Bob on Tim's seat), and a player who
  signed out of their own record, whose next act from that phone keeps the key again. Read it against
  `signout`: the share of sign-outs on a phone that the device hint remembered. It does not move for a
  row that the phone kept under other values (its zone, languages or text size changed after the save,
  or it is in a European zone now): the sign-out cannot find that row, which stays until "Forget this
  phone" or the yearly prune, as the privacy page says.
- **The passkey card.** `passkey_shown`: the "Remember me on this phone" card really showed (the phone can
  keep a passkey, no "Not now" hid it), at most once a UTC day per browser, counted by the browser
  through one small action (`passkeyCardAction`); `passkey_not_now`: a tap on its "Not now". Against
  `passkey_saved`, they say whether the card works.
- **Honest browsers only.** The limits above ("once in 30 days", "once a day", "once in its life") are
  kept by the browser: the day in `km_has_id`, which a script can write, and the day in the page's
  storage. A script that holds any valid `km_player` (a join gives one) can post `?do=renew` with an old
  day each time, and anybody can call `passkeyCardAction` or `signOutAction` again and again. Each call
  costs about as much as a page view, so it is no new kind of load, but it can inflate
  `session_renewed`, `passkey_shown`, `passkey_not_now` and `signout`. Read them as trends; a sudden
  jump with no jump in `pageviews` is a script.
- **The device hint.** The owner decided design B on 28 October 2026 (DECIDING rule 40, "A device hint
  asks 'Welcome back, Tim?'"). `hint_saved`: a join of the player's own record, or a sign-in into
  it, kept the key of the browser's values for that record. A new row and a row seen again both count.
  `hint_collide`: such a save in a match found the same key on another record of that match, seen in
  the last year. "Another record of that match" is a place of any status, or the organiser. A save with
  a match is a join, the create form, "That's me", "I'm in" on a held place or an invitation, "Take
  Danny's held place", "I'm Danny" on a held row, "Be their partner", or an email code typed on a match page. The email code on My
  matches, Telegram, a passkey and the personal link save with no match, so they never collide.
  `hints_pruned`: the rows that the hourly job deleted one year after their last use, at most 500 a run.
  `hint_signout`: "Sign out on this browser" took this browser's key off the record it left ("Not you?" above).
  Only the key that the values at the tap make: a key kept under other values of the same phone stays.
  A browser set to a European time zone sends no values and keeps no row, so no counter moves for it.
  `hint_objected`: a player switched on "Don't recognise my phones" on My matches (Thai PDPA s.32,
  DECIDING rule 40). The switch deleted every key of that player at once, and no door keeps one while it
  is on. A second tap and a tap to switch it off count nothing. Such a player's saves count nothing
  either: the save's own statement inserts no row and moves no counter. The switch shows on My matches
  with no phone too, while `DEVICE_HINTS` is not `off`, so a player with no key can count here. Read it
  against the players who have a key: a few is the right working; a steady rise says that the question
  or the privacy page troubles people. The operator's door counts the players under the mark:
  `select count(*) from players where hints_off is not null`.
  The deployment's switch is `DEVICE_HINTS`, read on the server: `off` keeps nothing and asks nothing, `save` keeps
  the key and asks nothing, `ask` keeps the key and asks "Welcome back, Tim?". Empty is `ask`. A word
  that the code does not know is `off`. Vercel applies a change at the next deploy, so `save` is the
  way to stop the question and keep the keys.
  Read the collisions against the saves that had a match. Above one in five, the key does not tell the
  players of this crowd apart: set `DEVICE_HINTS` to `save`, and the question stops. At one in ten or
  fewer, the question can go on.
  The operator's door reads the labels, the dates and the counts (`device_hints`), never the key.
  How well the keys tell phones apart is `GET /api/admin/hints-stats` (below, beside the read-only
  query door). Watch it after the key's second version, the iPhone first: every platform runs the
  three tests (the owner's "On everywhere", DECIDING rule 40), and Safari may add noise that differs
  between the browsers of one iPhone and between sessions. Read `?label=iPhone`: the keys divided by
  the players are the keys for each player, and most players have one phone. If iPhone players hold
  nearly three keys each and almost no iPhone key is shared, the noise changes the key, and the
  question, "Not me" and the sign-out's forget miss there. The same picture on `?label=Android%20phone`
  means a test changes between sessions there (a browser's own noise, or a timing). Either way, tell
  the owner: to turn the tests off on the iPhone, or everywhere, is the owner's decision.
- **The device hint's question.** "Welcome back, Tim?" on the match page (DECIDING rule 40), for a
  browser that knows nobody, once per match in a tab. `hint_asked`: the page showed the question, with
  "It's me" or with the record's own doors. `hint_doors`: of those, a question with the doors of a record
  that can prove itself (the email code, Telegram, Face ID). `hint_yes`: "It's me" signed the browser in,
  as "That's me" does, so `signin_thats_me` counts it too. `hint_no`: "Not me" deleted the key of that
  phone from that record. The record's next join or sign-in from a phone with the same key keeps it
  again, so the same question can come back (DECIDING rule 40). `hint_ambiguous`: two records or more in
  the match have the key, so no question. `hint_fresh`: the one record is a "second Tim": made in the
  last seven days, and never in a taken seat beside another person in a match that has already started
  (a match still to come does not count), so no question. Each is one upsert after the answer.
  Read `hint_yes` against `hint_asked` minus `hint_doors`: a low share means that the question reaches
  the wrong people. Read `hint_no` against `hint_asked` the same way: above one in five, set
  `DEVICE_HINTS` to `save`. Many `hint_ambiguous` or `hint_fresh` against few `hint_asked`: the key does not tell this
  crowd's phones apart. The rates are `rl:hint:*` (20 questions a day for one address, "Not me" and
  "It's me" too) and `rl:hint_match:*` (100 a day for one match, "It's me" too). "It's me" takes both
  before it reads anything, then the "That's me" rates.
- **Reading them.** Many `newid_name_here` with few `signin_thats_me`: players do not see the button.
  A high `newid_ua_ios_webview` against `ios_safari`: identities made in the home-screen icon or an
  app's view. `newid_src_wa` close to all new records: the jar is the WhatsApp tap itself.

## The passkey in the name field

The owner decided on 28 October 2026: "Yes, own name field (Recommended)". A phone that keeps a passkey
for Kicksmash offers the player's name above the keyboard ("Tim", then Face ID) when the player taps
their own name field. The field is in the match page's join forms, the create form, a crew's join form,
a competition's entry and its claim card. Never a field for another person's name.

- **What a view costs.** Nothing on the server but 32 random bytes and one HMAC for each page that a
  browser that knows nobody opens. The page carries its own challenge (`pageSignInOptions` in
  `src/lib/passkeys/page.ts`). No database read, and no call from the browser until the player picks
  the passkey. The browser loads the passkey library only when it says that it can offer a passkey in
  its autofill.
- **What a sign-in costs.** The same as the button's: one call, one spend row, one read of the passkey.
  Like the button's, the call carries the browser's device values (`passkeySignInAction(answer, { via,
  hint })`), and the device hint's one statement after the answer keeps the key (DECIDING rule 40).
  The challenge is good for ten minutes, and the page tells the browser when it ends
  (`src/lib/passkeys/autofill.ts`). The browser does not hand the phone a challenge in its last 30
  seconds. A live page's refresh brings a new one at no cost. On a page that stayed open longer, the
  player's tap in the field makes one options call, as the button does. The server's "expired" stays
  for a pick at the very boundary: the browser then asks for new options.
- **Counters.** `signin_passkey_autofill` counts each sign-in from the name field, beside
  `signin_passkey`, which counts every sign-in by passkey. `passkey_refused` counts the refusals of both
  ways. An expired page, or one that meets the kill switch, counts nothing. Compare
  `signin_passkey_autofill` with `signin_passkey`: the difference is the button.
- **The notice.** Each saved passkey sends "A phone now signs you in: iPhone, Safari. Not you? Remove it
  on My matches." It goes through the notice gate (sender `passkeySaved`, kind "changes"), after the
  answer. The inbox always keeps it. The record's own channel gets it while the player has "Match
  changes" on, and quiet hours hold it. It carries no personal link. It keeps that one gate: a phone is
  never shared (the owner's rule, DECIDING), and for a forwarded personal link a session kept the gate
  too on 28 October 2026 (option B, one gate, no new code; DECIDING rule 39 gives the reasons). The
  owner can ask for option A, the own channel always, also with "Match changes" off. That needs a path
  beside the gate (`releaseOf`).
- **The kill switch.** Set `PASSKEY_AUTOFILL=off` in Vercel (Production), then redeploy the latest
  production deployment. After the deploy, no page carries the challenge, and no name field asks the
  phone. A page that a browser opened before the deploy gets `autofill_off` at its next pick. That page
  then ends its request and drops the token from its name fields, until it loads again. It counts no
  refusal. The button "Sign in with Face ID or fingerprint" keeps working, because it never used the
  page's challenge. Empty, or any other value, leaves the autofill on.
- **The revert path.** The switch first: it needs no code change. When the code itself must go, revert
  the change with `git revert` in a pull request. No migration came with it, so the database needs no
  step either way. The page's challenge is in no table: its spend rows go with the rate rows after two
  days.
- **What nobody has checked yet.** A real iPhone: Safari, Chrome on iOS, a private tab and the
  home-screen icon (ROADMAP.md). Also the button while the autofill waits, and the first tap on a page
  whose challenge ran out. The browser suites prove it in Chromium only, with its virtual
  authenticator, which picks the passkey at once.

## From a shared link to a seat

Each step is a day counter in `metrics_daily`, keyed by the tag the link carries, so one query reads
the whole path. No step needs a migration, and no counter holds a name, an address or a token.

1. **The share.** Each share button on a match tags the match link it sends: WhatsApp `?s=wa` (and
   "Tell the group"), the Telegram share `?s=tg`, the "Copy link" button `?s=link`, and the
   phone's own share sheet ("Share…") `?s=share` (`tagMatchLinks`, `tagMatchUrl` and
   `nativeShareData` in `src/lib/share.ts`). A tap on a share button is not counted, because it
   leaves the app; the tag travels with the link instead.
2. **The view.** `view_src_<tag>`: the match page opened by a person with no seat on it and who is not
   the organiser, under the link's tag (`view_src_none` with no tag, `view_src_other` for a word
   the app did not write). Link previews and crawlers do not count, and that includes the WhatsApp
   preview, which the sender's own phone fetches (`viewCounter` in `src/lib/source.ts`). Only a
   full page load counts (`isFullPageLoad`): the browser sends `Sec-Fetch-Dest: document` for it.
   The 20-second refresh on a live night, a move inside the app and a prefetch send
   `Sec-Fetch-Dest: empty`, and a server action sends `Next-Action`, so they do not count. Next.js
   removes the `RSC` header before a page can read it, so that header cannot tell them apart. A
   browser too old to send `Sec-Fetch-Dest` (Safari before 16.4) is read by its `Accept` header: a
   page load asks for `text/html`, and the refresh asks for `*/*`. A reload by hand counts again,
   so read it as views, not people.
   While the organiser holds the only seat, the same view also counts `view_lone` (`viewCounters`,
   `organiserAlone`; since 15 October 2026). A new organiser's match that never fills has no seat to
   count, so `view_lone` is what says whether anybody opened its link at all. It costs one more counter
   upsert after the response, on such views only.
3. **The seat.** `join_src_<tag>`: a join from a browser that came through that tag in the last day
   (the `ks_src` cookie).
4. **The new record.** `newid_src_<tag>`: of those, a record made from a name alone.

Read it for the last four weeks: `select key, sum(value) from metrics_daily where day >=
current_date - 28 and (key like 'view_src_%' or key = 'view_lone' or key like 'join_src_%' or key like
'newid_src_%') group by 1 order by 1`. Then compare the steps for one tag. `join_src_wa` divided by
`view_src_wa` is how many WhatsApp visitors take a seat. A high `newid_src_wa` against
`join_src_wa` says those visitors are mostly new records (the jar above). `view_src_none` is
everybody who came without a tag: a link typed by hand, an old untagged link, or a search.
Counters start on the day this shipped (11 October 2026); `view_src_*`, `?s=tg`, `?s=link` and
`?s=share` have no history before it.

## The research desk (Tavily)

The free plan gives a thousand search credits a month. The hourly job spends them evenly: each run may spend up to twelve credits, only as far as the even pace allows, never the last five. Thirty listening queries in English, Russian and Spanish look for fresh threads (one credit each, daily, later when they yield nothing); thirty-three find queries map clubs, coaches, tournaments and communities in ten cities (every ten days); new clubs and coaches get their public contacts read once (ten pages for two credits). Hand searches for answer pages go through `POST /api/admin/research {"q": ...}` and are cached a week; `GET /api/admin/research` shows the meter, the pace, every query's yield and the finds. The board row "Tavily" reads Tavily's own meter. If credits run out early, lower `everyHours` in `src/lib/research/queries.ts`; if they are left over, raise `PLAN.reserve` down.

## Cron jobs

Three jobs call the app from Supabase `pg_cron` through `pg_net`, and the service board's `pg_cron` row says when each last ran. A fourth job clears pg_cron's own run log once a week (below).

- the hourly job → `/api/cron/hourly`. Vercel's own cron also calls it once a day at 07:00 UTC (`vercel.json`), which is all the Hobby plan allows. It has 60 seconds for everything. The score nudges take a 20-second share of that: in Telegram each nudge is the result card as a picture, rendered once per match (3 to 6 seconds cold, measured on 24 September 2026), so about four matches ending in the same hour fit in one run. A match past the share is not marked and goes the next hour; the run's `scoreRemindersDeferred` counts them. When that number is often above zero, the nudges need their own route.
  After it reads the clubs' feeds of free courts, the run offers each free court two to six hours ahead to the players whose want names that club, day and hour (`offerFreeCourts` in `src/lib/notify.ts`, the rules in `src/lib/domain/courtOffers.ts`): at most twenty notices a run, one per player, one court a day for each want, and a want that heard anything in the last six hours hears nothing. The run's `courtOffers` counts them, and each one is a `demand.court_offered` fact. The free courts come from a club's own feed or from a read of its booking platform from the last two hours (below), as the club page shows them (`freeCourtsState`). A club that runs its page here (approved) offers them, and so does a club that the directory lists, as the best times do. A club that only a player listed does not. Until 11 October 2026 only an approved club offered a court. Production had none, so no platform's read ever reached a want.
  Once a day, the first run after 03:00 UTC (after the day's backup) removes the player rows nothing ties to a person: no contact, no public profile, nothing in the database pointing at them (read from the schema; their saved clubs and a coach page with no lesson ever booked go with them; a note, a want or a seat keeps them), and at least 14 days old (`src/lib/domain/disposable.ts`, the owner's decision of 24 September 2026). `GET /api/admin/disposable` lists what today's run would remove and changes nothing; the run's `disposed` and the daily metric `players_disposed` count what went.
  Every run, near its end, sends what players' quiet hours held (the owner's decision D, 9 October 2026; `sendQuietSummaries` in `src/lib/notify.ts`): each person whose quiet hours ended with notices waiting hears once, one short message per channel they have (Telegram, email when activity emails are on, each push device; WhatsApp has no template for it, so a WhatsApp-only player reads the inbox), and those notices count as delivered. At most 200 people a run, read on the partial index `notices_due_idx`; the rest go the next hour. Then it prunes the inbox: rows older than 90 days (`INBOX_DAYS`), at most 5,000 a run, oldest by `notices_created_idx`. The run's `noticeSummaries` and `noticesPruned` count them, and so do the daily metrics `notice_summaries` and `notices_pruned`. The inbox grows by one row per notice per player, a few kilobytes a day at today's size; 90 days keeps it far below the database's 500 MB.
  Every run also deletes the device hints last seen more than a year ago, 500 at most a run (`pruneDeviceHints` in `src/lib/domain/deviceHints.ts`; the owner's decision of 28 October 2026), and counts them as `hints_pruned`. /privacy promises "one year after you last used it".
- the push job, a tick every 5 minutes → `/api/cron/push`, only when something is due (below): match reminders, the chat cards' reminders and Result buttons, waitlist offers, lapses, lesson reminders, the tournament's 15-minute notices, and the court reader's turn. A match reminder is a notice like any other: a player who switched reminders off gets none, and quiet hours never hold one (the match is within the hour). Every 15 minutes the job also reads the free court times of about half of the clubs on the booking platforms, from 06:00 to 23:00 in each club's zone (below).
- `kicksmash-sync`, every 10 minutes → `/api/cron/sync`: the coaches' calendars, both ways.

**The push job asks first** (migration 0104). The owner's decision of 7 November 2026: "Start the push
job only when something is due. The database checks first, and it calls the app only when a
notification waits." The job's command asks `kicksmash_push_due()` in the database, and calls the app
only on a yes. The function says yes for a match reminder within 95 minutes (push, Telegram, Discord,
LINE), a Telegram card of a match that started in the last day and was last rendered before the
start, a lapsed waitlist offer, an open lesson request whose time came, a lesson to remind within 20
hours, a tournament match within 21 minutes, and the court reader's turn. The reader's turn is its
last run (or its last skip with `SCRAPE_DISABLED=all`, `cron_scrape_skipped_at`) 12 or more minutes
old, and a club that a lane may pick in its day hours: the same club as `anyClubAwake` (listed, no
feed of its own, a booking link or a website on a platform's host). Each clause is a little wider
than the route, so the function may say yes when the route then finds nothing; it never says no when
the route would act (`tests/push-gate.test.ts` runs the route's own due functions beside it, and holds
the sources, the feed kinds and the platform hosts to the code). It reads and never writes, and it
says yes on any error of its own. It costs about 1 ms in the database, and about 6 ms as the first call in a new connection, as a pg_cron run is (Postgres 16 with the directory's 67 clubs, measured).
A new kind of work in the push route, or a new platform host, needs a new migration that replaces the
function; otherwise the work waits for a tick that something else wakes. The role `kicksmash` may call
it, for the day the app connects as that role (AGENTS.md rule 10); the API roles may not.

- **Starts a day.** Before: 288 push starts. Now: about 72 for the court reader (four an hour while a
  club is in its day hours: 05:00 to 23:00 Bangkok time, because Singapore's clubs wake an hour
  earlier), and one or two for each match reminder, lesson reminder and Telegram card's Result button.
  A Telegram card is refreshed once after its match starts: the edit moves its `updated_at` past the
  start, and `refreshStarted` and the gate take only a card rendered before the start, so a failed edit
  is tried again and a good one ends it. Until this change, the push job read every such card on every
  tick for a day. With today's one match in 14 days, that is about 75 a day, so about 210 fewer starts. The sync (144) and the hourly
  job (24, and Vercel's daily call) do not change: 457 starts a day before, about 245 now.
- **The tick.** The job writes `cron_push_tick_at` (epoch seconds) into `metrics_daily` on every run,
  and `cron_push_called_at` when it calls the app, in the same statement. The app still writes
  `cron_push_at` when it runs. pg_cron still runs the job 288 times a day, so its run log is the same.
- **The board.** The `pg_cron` row judges pg_cron by the tick (under 20 minutes) and the app by
  `cron_push_at` (under 8 hours, which covers the six quiet hours of a night with two to spare). It also
  turns red when a call two minutes old came 20 minutes or more after the app's last run: two failed
  calls in a row in the day, or the first failed call after a quiet night (`pushJobHealth` in
  `src/lib/ops/services.ts`). With no tick row at all, the job still has its command from before 0104
  (a deploy that came before the Migrate workflow, or a migration that failed), so the row judges the
  app's last run by the old rule, under 20 minutes, and says "no tick yet". The admin page's "Push
  cron" line asks the same.
- `POST /api/admin/cron` writes the same command (`jobCommand` with `gated` in
  `src/lib/ops/cronJobs.ts`) where `kicksmash_push_due` exists. On a database without 0104 it writes the
  command from before 0104, because a gated job would fail on every tick, and its answer says so
  (`pushGated: false`). `tests/cron-jobs.test.ts` holds the code and the migration together and runs the
  job's command.

**The three definitions live in the repository** since migration 0069 (`src/lib/ops/cronJobs.ts`,
held to the migration by `tests/cron-jobs.test.ts`). Before that they existed only in the database's
`cron.job`, typed by hand with the secret in each job's text. No job's text holds it now: each reads
`kicksmash_cron_secret` from Supabase Vault when it runs.

- `GET /api/admin/cron` lists the jobs, the run log's cleanup too, and how each one's last run went.
  The read-only door can see them too (`cron.job` without its `command`, and `cron.job_run_details`).
- `POST /api/admin/cron` stores the app's own `CRON_SECRET` in Vault and schedules the three jobs,
  replacing any job typed by hand that calls the same routes. Call it once on a new database, and
  again the day `CRON_SECRET` changes on Vercel, or every job gets `unauthorized` from then on.

**pg_cron's run log is cleared once a week** (migration 0101). The owner's decision of 15 October
2026: "Yes, weekly cleanup (Recommended)". pg_cron writes one row to `cron.job_run_details` for each
run of each job. That is 456 rows a day: 288 from the push job, 144 from the sync, 24 from the hourly
job. (The push job still runs 288 times a day since migration 0104; most of its runs call nothing.) Nothing deleted them. On 15 October 2026 the table held 18,071 rows and 7.27 MB, the largest
relation in a 32 MB database, and 11,687 of those rows ended more than 14 days ago.

- `kicksmash-cron-log-cleanup` runs at 03:17 UTC each Sunday. It deletes the rows that ended more
  than 14 days ago, and nothing else. The log then keeps 14 to 21 days, about 9,600 rows at most.
- A run that is still going has no `end_time`, so it stays. A job that runs at least once in 14
  days keeps its last run, which `GET /api/admin/cron` shows. The four scheduled jobs all do that.
  A job that has not run for 14 days, for example a paused job (`active` false), loses its last run.
  `GET /api/admin/cron` then shows its `lastStatus` and `lastStart` as null.
- `CRON_LOG_CLEANUP` in `src/lib/ops/cronJobs.ts` holds the same definition, and
  `tests/cron-jobs.test.ts` holds it to the migration. The job needs pg_cron only, not a secret, so
  `POST /api/admin/cron` does not touch it.
- A delete frees space inside the table for the next rows. It does not give the space back to the
  disk. The table now stops growing, and `pg_database_size` does not fall. A `vacuum full` gives the
  space back, but it locks the table while it runs, so the job does not do it.

## Free court times from the platforms

DECIDING rule 35, the owner's decision of 10 October 2026: Kicksmash reads the free court times that
the booking platforms show on their public club pages, and accepts the risk of being blocked.

**The job.** `scrapeIfDue` in `src/lib/booking/scrape.ts`, called at the end of each push tick. A run
starts when the last one began 14 minutes ago or more (`SCRAPE.dueMs`), so it runs on every third
tick, every 15 minutes, and the push job's gate calls the app for it (above). Each platform picks its
own clubs, at most twelve: listed, no feed of their own, a link on that platform, and in its day
hours. The link is the booking link, else the website (the directory lists most clubs with the
platform's page as their website and no booking link). Every such club is due when its last read is
29 minutes old (`SCRAPE.clubDueMs`), and the oldest cache goes first. So a club that one run reads
comes due two runs later. The clubs fall into two groups, each run reads one group, and each club is
read every 30 minutes. At twelve clubs a lane, a platform keeps that pace for 24 clubs (Playtomic has
20). Past 24, the oldest still go first, and each club waits longer.
**The quiet hours.** The owner's decision of 7 November 2026 (DECIDING rule 35): "Run the court reader
less often. Run it every 30 minutes, and only from 06:00 to 23:00 Thailand time." A club is read from
06:00 to 22:59 in its own zone (`SCRAPE.dayFrom`, `SCRAPE.dayTo`): the clubs are in Bangkok and
Singapore, and Singapore's clubs wake and sleep an hour earlier on a Bangkok clock. A club with no
zone keeps Bangkok's hours. The hour is Postgres's own, so the query takes `clubs.tz` as it is, and every
door that writes the column checks the name first (the claim, a player's club, the manage page,
`scripts/import-clubs.mjs`). Postgres's list of zone names would cost about 73 ms a query in
production (measured on 7 November 2026), so the query does not ask it. When no club is in its day hours the run
is `{ skipped: "night" }` and writes nothing, so the first tick after 06:00 finds the read due. The
first runs of the morning read every club in full (the kept days miss the new day), twelve clubs a
lane a run, so the night's backlog takes the first two runs. `SCRAPE_QUIET_HOURS=off` reads at every
hour; only the browser suites set it. The service board's line for a platform stays green through the
night and says "quiet hours".
Until 11 October 2026 only a club that people used was due after 14 minutes, and any other club waited
an hour. Production had no such club on a platform, so each club was read once an hour. From then until
7 November 2026 every club was due after 14 minutes, on every five-minute tick, day and night.

Each platform has its own lane: one request a second, at most eight requests a club. The run stops
before 45 seconds, or before 50 seconds less the push tick's own time. A full read covers three days,
about once an hour (`fullDueMs`, 58 minutes). Between full reads, a club has today alone read and keeps
the later days of its last full read. A lane makes at most three full reads a run (`fullPerLane`). A
club past them has today alone read, and its full read waits for its next visit, never past 88
minutes (`fullLateMs`). With a visit every 30 minutes, the next visit comes at 90 minutes, so a club
whose full read waited gets it then, past the cap: each club's full read comes every 60 or 90 minutes. Playtomic reads today in one request:
the cache keeps the club's tenant id (`ref`), and the reader then skips the club page. The cache also
keeps a key of the link that the read came from (`linkKey`, eight hex digits, never the link). The run
uses the kept id, the kept days and a kept good read only while the club's link gives the same key.
After a change of link, the club gets a full read at its next visit. A full read reads the club page
only when the function instance has no copy of that page from the last 24 hours. The run writes the
free courts into `clubs.availability` and `availability_at` as pieces that never overlap: for each piece, the courts
free for the whole of it. A link no reader can read is written as an error with no request, so it
moves to the back. A read that times out keeps the club's last good read: only `availability_at`
moves, so the club goes to the back and its times show as long as they would have. A feed the club
shared always wins.

**The readers.** Playtomic, MATCHi and Book & Go, one file each in `src/lib/booking/adapters/`.
Book & Go clubs book on their own domain, so `BOOKANDGO_APPS` in `bookandgo.ts` maps each booking
host to the club's app (Prime Padel 39, MBP Sports 51, Sterling 83). A new Book & Go club needs one
line there, and its club row needs `booking_platform = 'bookandgo'`, because no link names the platform.

**The cost.** No invocation of its own: it rides the push job, and since 7 November 2026 its turn is
most of the push job's starts (about 72 a day). It adds no table. A run with nothing to read costs one
write and two reads of `metrics_daily`, one read of `clubs` for the day hours, and one small query for
each platform.

The requests a day. "11 October to 7 November" is `metrics_daily` for 6 November 2026 (every club
every 15 minutes, day and night). "Now, at most" is a club's full read every hour and one read of
today between, for the 17 day hours of each club. The cap of three full reads a lane makes some full
reads come at 90 minutes, so Playtomic sends less: `tests/scrape.test.ts` ("21 clubs") measures 96
requests an hour for 21 clubs, about 1,630 a day. Mandala Racquet Club's Playtomic link
(`the-mandala-club`) is not in production yet: a change to `data/clubs.json` reaches production only
through a migration.

| Platform | Clubs read | 11 October to 7 November (6 November) | Now, at most |
|---|---|---|---|
| Playtomic | 20, and 21 with Mandala | 3,658 | 21 × (4 + 1) × 17 = 1,785 |
| MATCHi | 2 | 480 | 2 × (4 + 2) × 17 = 204 |
| Book & Go | 5 | 752 | 5 × (4 + 2) × 17 = 510 |

Before 11 October (a full read every hour, day and night) Playtomic sent about 1,730 a day, MATCHi
about 180 and Book & Go about 270.

A Playtomic full read is at most the club page and three days, and a read of today is one request
(the tenant id above). MATCHi and Book & Go read their club page or their list of locations again for
today, so a read of today is two requests. The two Prime Padel clubs share one Book & Go app, and the
lane's cache answers the second club, so Book & Go sends less than the table says. The pace does not
change: one request a second for each platform, at most eight a club, and a stop at the first block.

The function time. Since 7 November 2026 a run comes every 15 minutes in the day hours, about 72 runs
a day. A run in steady state sends Playtomic 19 to 35 requests, 24 on average (`tests/scrape.test.ts`,
"21 clubs": a cycle of six runs, 90 minutes, sends 144), so it takes about 25 to 35 seconds. The lanes
run side by side, so the slowest lane sets the time. That is about 30 to 40 minutes of function time a
day, about 16 to 20 hours a month. From 11 October to 7 November 2026 it was 288 runs of 15 to 20
seconds, about 72 minutes a day; before 11 October, 96 runs of about 25 seconds, about 40 minutes a
day. On the Hobby plan that time counts against the provisioned memory, not the active CPU, because
the run mostly waits: at the 2 GB a Hobby function has, about 32 to 40 of the 360 GB-hours a month
(9 to 11%; it was about 72, 20%). The worst case is every run at its full 45 seconds: about 54
GB-hours (15%; it was 216, 60%). That happens only when a platform is slow on every run, and
`scrape_cut_<platform>` then shows it. Each run sends at most 45 requests to each platform and writes
at most twelve club rows for each. The cap of three full reads a lane delays a full read by one visit
at most, so the full reads of a group come in waves: steady runs send 19, 20, 31 or 35, never more
than 35. The first runs after 06:00 are the exception. Then the kept days of each club miss the new
day, so each club gets a full read past the cap: twelve clubs, then the rest, so 45 and 40 requests.
The first of those runs fills its 45 seconds, so its twelfth club is cut short and read on the next
run (`tests/scrape.test.ts`, "the first runs after 06:00"). Until 7 November 2026 the same came in the
three ticks after the clubs' midnight, 32, 32 and 20 requests; the clubs now sleep through midnight.
The first runs of the code that adds `linkKey` did the same once, because no older read had a key. A
club whose link changed also gets one full read past the cap.

**The egress** (Supabase, 5 GB a month). A read from a platform keeps three days on the club row.
Measured on the fixtures (10 October 2026): one day of The Cage Padel Tribe is 9 pieces and 0.7 KB,
the worst day (the count changing every half hour, 07:00 to 23:00) is 32 pieces and 2.5 KB, and the
cache without its slots is about 0.3 KB. Nothing reads the whole cache on a hot path. The pick selects
six columns and the cache without its slots: at most about 4 KB for each platform a run, so at most
about 26 MB a month for three platforms at 72 runs a day, and about 10 MB at today's 27 clubs (it was
about 100 MB and 25 MB with a run on every five-minute tick). `/clubs`, the city pages, the API and MCP read only the next 26
hours of each club's slots: about 1 to 3 KB for a club with a fresh read, so up to about 60 KB a render
with 20 such clubs. The picker lists and the Telegram place keyboard read no cache at all. The hourly
court offers read the slots two to seven hours ahead for at most 30 clubs: at most about 25 MB a month.
A club's own page reads its whole row: about 2 to 8 KB. Before the review of 10 October 2026, the pick
alone would have read about 2 GB a month, and each `/clubs` render about 0.6 MB.
The best times (DECIDING rule 36) read the slots of the next seven days, cut in the database
(`clubFeedColumns`): about 2 KB for a club with a typical three-day read, 8 KB at the worst. The
create form reads at most 12 clubs, the person's own and the nearby ones, so a landing view in
Bangkok costs about 25 KB of egress and carries about the same to the browser (about 100 KB at the
worst). /play reads at most 30 clubs, and only while a city has fewer than three open games. A
"times?" reads at most 42, once a minute in a chat at most.

**The switches.** Two, and the first needs no deploy at all:
`POST /api/admin/metrics {"key":"scrape_off_playtomic","value":1}` (or `scrape_off_all`) stops that
platform at the next run, and `"value":0` starts it again. `SCRAPE_DISABLED` on Vercel takes platform
ids with commas (`playtomic,matchi`), or `all`. Vercel gives a running deployment the variables it
was built with, so a change there takes effect only after a redeploy of the same code.

**The checkout.** "Book and pay on Playtomic" on a match page opens Playtomic's own checkout, filled in
(the owner's decision of 11 October 2026, DECIDING rule 36). It needs the exact starts the reader keeps
(`offers`, about 1 KB a club, read by the match page only). `POST /api/admin/metrics
{"key":"checkout_off_playtomic","value":1}` (or `checkout_off_all`) turns it off with no deploy: the
reader keeps no offers from its next read of each club, and a read that times out over a good read drops
them too. The match pages then give the day page. A platform at rest, or switched off with `scrape_off_*`,
writes no rows, and its last offers fill a checkout until they are 90 minutes old (`CHECKOUT_FRESH_MS`).
So the checkout stops from the next read of each club, and within 90 minutes at most; `"value":0` turns
it on again. Each read of a club page checks that its script still builds the link. When the known
script is gone and no script found builds it, the row `checkout_builder_lost_playtomic` is 1, the
counter `checkout_lost_playtomic` counts the checks, the service board's Playtomic line says "checkout
off", and the checkout stops the same way (from the next read of each club, within 90 minutes at most)
until a read finds the builder in a new script (`checkout_found_playtomic`, and
`checkout_builder_playtomic` then names it).
A look for the builder costs at most two requests, one read a run.

**The back-off.** A 401, 403 or 429 stops that platform for the run, and so does a challenge: an
`x-amzn-waf-action` or `cf-mitigated` header, or a 202 or 405 on a GET (AWS WAF's challenge and
captcha; Playtomic runs behind CloudFront). The platform then rests for six hours, then a day, then a
week for each block after that. A clean read starts the ladder again. The rows are
`scrape_rest_until_<platform>` (epoch seconds) and `scrape_rest_level_<platform>` in `metrics_daily`.
A redirect to a sign-in page is a block too. A "changed" result (the reader no longer finds the page
it knows) at one club is that club's error: a stale or mistyped link. It stops the platform only when
a second club says it in the same run, or when the club read clean last time. The stop holds until a
deploy of new code (`scrape_stop_<platform>` holds the commit it belongs to), so a redeploy of the same
commit keeps it.

**The counters**, one a day in `metrics_daily`: `scrape_ok_<platform>`, `scrape_blocked_<platform>`,
`scrape_changed_<platform>`, `scrape_error_<platform>`, `scrape_requests_<platform>`,
`scrape_cut_<platform>`, `scrape_unreadable_<platform>` (a club whose link no reader can read: each such
club once a day, the first time that day it is written, never as a read that failed),
`scrape_clubs_fresh`, and `cron_scrape_at` for the last run. Until 11 October 2026 the unreadable
counter counted a club only when it was first written, so Kross Padel Indoor, first written the day
before the counter existed, was never counted. The service board has one line for each platform with
a reader: fresh (the clubs read clean in the last hour, by the time of the read itself), resting
until, stopped, or off, and the listed clubs on it that the job never reads (a platform named with no
link on it, or a link no reader takes). A platform that listed clubs name and no reader reads (The
Padel Society, PodPlay, Playbypoint) has a line of its own, "no reader", with the number of its
clubs (`scrapeBoard`, `coverageOf`). A stopped platform is red, and the owner hears once a month.

**When a club's read fails.** The club's cache keeps `error` as the reason and the status
("error", "timeout", "blocked 403"), which is what the pages and the counters read. Beside it,
`why` holds the cause in a few safe words, built only from known parts: the reader's step ("club
page", "availability <day>", "locations", "court-bookings <day>", "frame") and the error's class or
HTTP status ("availability 2026-10-10: RangeError", "club page: HTTP 500", "court-bookings
2026-10-10: TypeError ECONNRESET"). Anything else in the message is dropped, so it never holds a
link, an address, a body or a token. Every reader names its steps in that shape: Playtomic, MATCHi
("club page", "availability <day>") and Book & Go ("locations", "court-bookings <day>"). No page, no API shape and no list read of
free courts shows `why`. Ask
`select slug, availability->>'error', availability->>'why' from clubs where availability->>'error'
is not null`. The push job's answer also lists every club whose read failed (`scrape.failed`), a
timeout over a good read included,
and pg_net keeps that answer for about six hours in `net._http_response`, which outlives Vercel's
hour of logs. A request that the run's own deadline cuts short is not the club's failure: the club is
not written and stays due for the next run, and its last good read keeps showing. The one exception
is the lane's first club in a fair run (30 s or more; the push job passes 50 s less its own work): it
did not fit even then, so the next run would cut it again and read no club behind it. It goes to the
back of the queue. With a good read behind it, that read stays; with none, it is written as "timeout"
with `why` "frame: budget". A run on a very busy tick has
less than 30 s, and a first club it cuts is not written: the next fair run reads it.

**When clubs are cut.** `scrape_cut_<platform>` counts the clubs whose read the run's deadline cut
short, at most one a lane a run. A few cuts a day are normal: a lane of twelve clubs can run out of
its 45 s (Playtomic's first run after 06:00 always does), and the push job leaves the read less time on a busy
tick. A "frame: budget" row means that
one club did not fit in a fair run, so read that club's requests (the platform was slow, or the club
needs more requests than its neighbours). Ask
`select day, key, value from metrics_daily where key like 'scrape_cut_%' order by day desc limit 14`,
and `select slug, availability_at from clubs where availability->>'why' = 'frame: budget'`.

**When a platform blocks us.** Do nothing that gets around it: no other address, no browser
disguise, no captcha service, no sign-in. (The one read of a pasted link, below, poses as a chat
app's preview robot by the owner's word. It is no way around a block: it stops at the first 401, 403
or 429, and it does not read a platform that rests or that a switch holds.) Let the rest run out. If it blocks again after a week,
put the platform in `SCRAPE_DISABLED` and tell the owner in one line. A club on that platform can
still share its own feed. **When a platform's page changes**, fix the reader in
`src/lib/booking/adapters/<platform>.ts` with a test from the new page, and merge: the deploy of the
new commit starts it again. A challenge is not a changed page: never fix a reader to get past one.

**Where the bot answers for itself.** Every request names `https://kicksma.sh/about` in its
User-Agent, and `/about` has a KicksmashBot section: what it reads, how often, that it stops, and the
address to write to. robots.txt does not bind a reader (DECIDING rule 35): the Playtomic reader reads
paths Playtomic's robots.txt disallows, under the owner's decision of 10 October 2026.

**A pasted booking link.** "Paste your booking" (the owner, 11 October 2026) reads a link that a person
pastes, once, as WhatsApp's link-preview robot reads it (DECIDING rule 35). The User-Agent is
`PREVIEW_USER_AGENT` in `src/lib/booking/unfurl.ts`. It starts with `WhatsApp/2` and still names
KicksmashBot and `/about#bot`. The read goes only to a host in `PLATFORMS`, over https. It follows
three redirects at most, stops after four seconds, and reads 256 KB of the page at most. It keeps the
title, the description, and the kind of link and the match id from a Branch link. It never logs the
link, because a pasted link can carry a token. It does not read a platform while `SCRAPE_DISABLED`,
`scrape_off_<platform>`, `scrape_off_all` or `scrape_rest_until_<platform>` holds it: the switches of
the reader of free court times hold this read too, and `paste_preview_off` counts each skip. Each
caller gets thirty pastes a day (`rl:paste:*` rows; in the bot the key is the Telegram account). The
bot's "Create match" tap reads the person's words again, never the link, and counts as a paste too.
A paste opens a link only when its words leave out the club, the day or the time.
In the bot, a private message that is no booking costs no read; one with a day and a time but no
platform's link costs one read of the listed clubs. `tg_match_by_paste` counts the matches the bot made
from a paste. Two day counters
show whether platforms still answer: `paste_preview_ok` and `paste_preview_fail`. When
`paste_preview_fail` climbs and `paste_preview_ok` stays at zero, a platform changed its preview or
stopped it. The form still fills from the person's words, so nothing breaks; tell the owner in one
line.

**book@kicksma.sh.** A mail to book@ is a paste by email (DECIDING rule 36, the owner, 11 October
2026). It arrives through the same Resend webhook as claude@ and feedback@ (`/api/inbound/resend`).
Each door is its whole address at kicksma.sh, and a mail that also goes to claude@ stays on the desk.
The answer goes from `Kicksmash <book@kicksma.sh>` through Resend, once, with the filled form's link.
Kicksmash opens no link of the mail and keeps nothing of it: no desk row, no body, no address in a log
line or a counter. Three limits hold it, all in `metrics_daily` with no address in the key:

| Limit | Number | Row |
| --- | --- | --- |
| Answers to one address a day | 3 (`LIMITS.bookMailAnswersPerAddressPerDay`) | `rl:bookmail_to:<hash of the address>` |
| Reads for one sender a day (the paste limit) | 30 | `rl:paste:mail:<hash of the address>` |
| Answers from book@ a day, all senders together | 30 (`LIMITS.bookMailAnswersPerDay`) | `rl:bookmail:day` |

The cap is thirty, not a hundred, because Resend's free plan sends 100 emails a day for the whole
app. Thirty answers leave seventy for the match notices and the codes. Thirty a day is up to 900 a
month, which is 30% of Resend's 3,000. Each answer counts in `emails_sent`, so the service board's two
Resend lines and the bounce rate include book@; an answer Resend refuses counts in `emails_failed`. A sender's address can be faked, so one address gets
three answers a day, and the cap counts every sender together. A refused mail, or a send that Resend
refuses, gives its places back. A mail delivered twice is answered once (`rl:bookmail_id:<Resend id>`).
A mail that quotes book@'s own answer (the form's address is in it) gets no answer, so a reply or a
robot that quotes cannot make a loop. An address that bounces or complains is marked in `email_marks`,
and book@ never writes to it again: that is the one address Kicksmash keeps.

Two day counters show the door: `book_mail_answered` and `book_mail_skipped`. The webhook writes each
outcome to Vercel's function log as `book_mail` and the outcome, with no address: `answered`, or
`skipped:` and the reason (`sender`, `machine`, `own`, `quote`, `nothing`, `again`, `limit`, `cap`,
`marked`, `send`). When `book_mail_skipped` climbs and `book_mail_answered` stays at zero, read those
lines in the runtime log of `/api/inbound/resend`. If book@ gets no mail at all, Resend's receiving
domain may not route that address: send one test mail and look for `email.received` in Resend. The
paste box on the first page names book@ only while `RESEND_WEBHOOK_SECRET` and `RESEND_API_KEY` are
both set (`bookMailOpen`). On 11 October 2026 no mail had reached book@ yet.

**A booking screenshot.** "Add screenshot" in the landing page's paste box sends one picture to the
AI model for one read (DECIDING rule 9, the owner, 11 October 2026). The call uses `ANTHROPIC_API_KEY`
(with `ANTHROPIC_WORKSPACE_ID` when it is set) and the model that `LISTEN_MODEL` names, and
`recordModelCall` counts its tokens with every other call. A 1568-pixel screenshot is about 1,600 tokens in and a short answer out: about one US cent.
Kicksmash keeps no picture, no reply and no log line of either. Four limits come before the call.
The key and the month's spend come first, so a refused key or a spent month takes nothing from the
other limits. While the key is refused or the spend is at the cap, the paste box does not show "Add
screenshot" (`screenshotOffered`: one read for each server instance every five minutes).

| Limit | Number | Row |
| --- | --- | --- |
| Reads for one address a day | 5 (`LIMITS.bookingShotsPerIpPerDay`) | `rl:shot:<hash of the address>` |
| Reads a day, all addresses together | 20 (`LIMITS.bookingShotsPerDay`, the owner's number) | `rl:shot:day` |
| The month's spend | the owner's cap, `ANTHROPIC_MONTHLY_CAP_USD` | `anthropic_cost_cents`, else `anthropic_in` and `anthropic_out` |
| The key | no call while the last answer was a refusal | `anthropic_refused_at` against `anthropic_ok_at` |

Each screenshot also counts as one paste (`rl:paste:*`, thirty a day). A call that Anthropic does not
accept gives its place under the twenty back. At one cent a read, twenty reads a day cost about six
US dollars a month. Three day counters show the door: `paste_shot_ok` (a read with a booking in it),
`paste_shot_fail` (a read with none) and `paste_shot_off` (no call: a file that is not a JPEG or a
WebP, no key, the five, the twenty, the cap or a refused key). Two refusals do not count there: the
paste limit, which the box says as a paste's limit, and an upload that the action refuses by its size
or its shape before it reads the file. When `paste_shot_off` climbs while the key works, the twenty are spent early: tell the
owner the number, because the cap is the owner's. The landing page's function may run 30 seconds
(`maxDuration` in `src/app/page.tsx`), because the call may take 20.

## The Sunday digest, one line to watch

`Funnel: visitors · matches → filled → scores · card views` is the week in five numbers: page renders (bots excluded); the matches that started in the last seven days (tournaments and cancelled matches left out); those that filled, with three or more of the four seats taken; those with a score; result-card renders. The middle three count the same matches, so the line shows where a match is lost. Until 24 September 2026 the middle read matches created, joins and matches with a result, three different sets, and it could not show that 10 of 13 past matches never filled while all 3 that filled got a score. A step that does not move for four weeks gets a design change, not a marketing push. The score nudge (every player, once, on their channel) and "same time next week?" exist to move the last three.

The digest is the first thing the hourly listening step does on a Sunday from 07:00 UTC, and the next hour tries again until it goes. A digest that fails is an error on `/admin` with the path `listen/digest`. Before 24 September 2026 a failure left no trace, and the digest of 20 September never arrived.

## Handover for a fresh session

Everything a session needs to continue the work is in the repository and in the plan; a fresh
cloud or local session (Claude Code, Antigravity, or another coding agent) reads this file, `AGENTS.md`, `CLAUDE.md`, `docs/DECIDING.md` and the plan, and knows what the owner
and the previous session knew.

**The plan** is `ROADMAP.md`: what is built, what is next, and the small open items, with
`docs/VISION.md` for who it is for. The artifact "Kicksmash Open Court Plan"
(https://claude.ai/code/artifact/00649e1d-fa25-4831-9411-e31c98d1b7d2) holds the decisions up to
13 September 2026 and has not been revised since; read it for history, not for the state.

**Standing rules from the owner** (in force since 8 to 13 September): optimise for wall clock time first and for credits second, and let every change improve scalability or leave it where it was (13 September; the working version is in `.claude/skills/ship/SKILL.md` and AGENTS.md rule 12). The owner is non-technical
and only creates accounts, taps approvals and pays; times to the owner in Thailand time; never
post anywhere public, never email anyone except the thank-you a shipped note earns (CLAUDE.md
order 5) or a message the owner asked for, never spend money, never commit a secret; anything
outward-facing (press, founding-club emails, Reddit, Hacker News) waits for the owner's tap in
Telegram; free tiers until fifty emails a day; Porkbun keys stay out of Vercel; personal tokens
and manage links never in public data; never interpolate a `Date` into a raw `sql` template;
`pnpm db:push` is disabled (it would drop the RLS policies), migrations go through
`pnpm db:generate` and reach production through the Migrate workflow when they merge; no model identifiers in commits, pull requests or
code; Claude Code sessions end commits with the `Co-Authored-By` and `Claude-Session` trailers (other agents follow the same no-model-identifier rule); three languages with
identical message keys; a unit test with every change; a browser suite where pages or bots change.

**The pipeline** (owner's word, 10 September, with the gate added on 12 September): one pull request
per feature or area with its adversarial review run while CI runs and fixed on the same branch before
merging. Before any push, `bash scripts/gate.sh` (typecheck, lint, schema versus migrations, the unit
suite), which a Claude Code hook in `.claude/settings.json` runs by itself and which blocks the push
when it fails (Antigravity and other agents do not run `.claude/` hooks, so they must run the gate directly before pushing); `GATE_E2E=<suite> bash scripts/gate.sh` adds a production build and the one browser
suite that covers the change. CI runs everything, including the unit suite a second time on a real
Postgres. Squash-merge, then reset the working branch (the one the owner names for the session) onto
main; a health check after each deploy and the full production check once per batch; a side branch
`<working-branch>-<topic>` for disjoint parallel work; never stop with work in the queue, book a return
when waiting; end every batch with three lines: what shipped, what is next, what needs the owner.

**Operator endpoints** (bearer `CRON_SECRET`, also accepted: the Vercel token):
`/api/admin/errors`, `/api/admin/services`, `/api/admin/feedback`, `/api/admin/research`,
`/api/admin/answers` (answer pages, IndexNow on publish), `/api/admin/outreach` (the press desk:
drafts wait for the owner's tap; nothing here sends), `/api/admin/notify` (one line to the owner's
Telegram), `/api/admin/metrics`, `/api/admin/sql` (the read-only query door, below),
`/api/admin/hints-stats` (the device keys in counts, below), `/api/admin/merge-players` (below),
`/api/admin/cron` (the scheduled jobs, above), `/api/admin/played-match` (a match that was played with no
match page, written as it was: `POST { startsAt, tz, durationMinutes?, venue?, teamA: [id or name, …],
teamB: […], sets: [[a, b], …] }`; a name makes a new record, nothing is announced, and a second call
with the same organiser and start writes nothing), `/api/admin/match-reel` (the reel of a filmed match is on the store, show it on the match page:
`POST { code, host, token }`, `DELETE { code }`; the files are `{host}/r/{token}/tall.mp4` and `wide.mp4` on
the reel host, the players of the match see the reel with no end date (DECIDING rule 41), and the answer never repeats the
token), `/api/reel/upload` is not an operator route: the reel host calls it with the upload's own ticket when a
player's film is joined, and the owner then hears "A match video is here" on Telegram), `/api/admin/match-stats` (the numbers of a filmed match:
`POST { code, stats: [{ player, partner?, kind, value, margin? }] }`, the answer says what was saved and
what was refused and why; a heart rate is refused only for a player who switched off "Keep my heart rate").

## What the session's environment must hold

A cloud agent session (Claude Code or Antigravity) runs in a fresh container with no socket to the database and no
credentials of its own. On 23 September 2026 the environment was emptied on my advice — the advice
was about moving the *migration* secret to GitHub, and it was read as "clear the lot". It cost that
day's work: the Resend log could not be read, `claude@kicksma.sh` could not send, and every
production question fell back to a tool that asks the owner to approve it one query at a time.

So this list is the contract. Each name is read straight from the environment by the scripts above;
none of them is ever written to a file or typed into a command, and the harness refuses a shell
command that carries a credential in its text, which is why the variable has to exist rather than be
fetched and pasted.

| Variable | What stops without it |
| --- | --- |
| `CRON_SECRET` | every `/api/admin/*` endpoint: the feedback desk, errors, services, metrics, and the read-only query door |
| `RESEND_API_KEY` | reading whether a message was delivered or bounced; sending as `claude@kicksma.sh` |
| `VERCEL_TOKEN` | the deploy state at the end of `prodcheck.sh` |
| `PORKBUN_API_KEY`, `PORKBUN_SECRET_API_KEY` | the Monday domain-expiry check above |
| `KICKSMASH_BASE` | optional; defaults to `https://kicksma.sh` |

GitHub cannot stand in for this. A repository secret can be *used* by a workflow and never *read*
back through the API — that is the whole point of it — so `DIRECT_DATABASE_URL` reaching the Migrate
workflow does nothing for a session that needs to ask a question now.

**Where secrets live across agents.** Do not use Supabase, Vercel, or GitHub as a shared agent secret store: `/api/admin/sql` hides secret columns and the Supabase MCP pauses on every query, Vercel holds only runtime variables that `kicksma.sh` itself needs, and GitHub secrets are write-only to workflows. Store each runtime secret where its code runs (web-app keys in Vercel, reel-pipeline keys such as `roteo-secret`, `anthropic-secret`, `runner-secret`, and `epidemic-secret` in Modal secrets, `pg_cron` secret in Supabase Vault, migration/CI secrets in GitHub Actions), keep the owner's password manager as the master copy, and configure the short session key list above once in each agent platform's own secure credential store. Prefer hiding third-party APIs behind one runtime door (`/api/admin/*` with `CRON_SECRET`, or a Modal function with `modal.Secret.from_name(...)`) so new agents need almost no keys of their own.

**The read-only query door.** `GET /api/admin/sql?q=<one select>` with the operator bearer answers
rows as JSON, capped at 500.

It was refused once, in the shape "`postgres` runs your select inside a read-only transaction", and
the refusal was right: `players.personal_token` signs a person in on any device, so "read
everything" is also "become anyone". It reads through `kicksmash_reader` now — a `nologin` role with
`select` granted **per column** and never on a token, a manage code, an invite code, a hashed
one-time code or a push subscription's keys (migration 0067, generated from the schema by
`src/lib/db/readonly.ts`). A query that names a hidden column is refused by Postgres itself, and so
is `select *` on a table that has one; the error names the column. Tables with nothing hidden keep
`select *`. The role also bypasses Row Level Security (migration 0068): every table has it on and no
policy names the reader, so without that every answer was zero rows, with no error. Rows are not the
secret; the columns are.

Four locks, and only the last one matters: the operator token; `checkReadQuery` (one statement, must
start with `select` or `with`); a `read only` transaction with an eight-second timeout; and
`set local role`. Filtering the *answer* was considered and is unsound —
`select to_jsonb(p) from players p` carries the same value under another key, so the stop has to be
in the database.

`tests/readonly.test.ts` regenerates the grants from the live schema and fails when they differ from
the migration, and fails again when a new column looks like a credential and is on neither the
hidden list nor the reviewed-safe list. A new token cannot reach production ungranted or unnoticed.

**The device keys in counts.** The read-only door cannot say how many device keys are unique,
because its role never sees `device_hints.key`. `GET /api/admin/hints-stats` with the operator
bearer answers it, the owner's question of 30 October 2026: "how many uniques and how many are
indistinguishable?". It runs one statement with the app's own role (`hintKeyStats` in
`src/lib/domain/deviceHints.ts`), and the keys stay inside that statement. The answer is counts only:

```
{ "ok": true, "label": null, "players": 7, "keys": 9, "distinctKeys": 6, "unique": 4, "shared": 2,
  "indistinguishablePlayers": 5, "groups": [{ "size": 1, "keys": 4 }, { "size": 2, "keys": 1 }, { "size": 3, "keys": 1 }] }
```

`players` have at least one key; `keys` are the rows (one for each player and phone); `unique` keys
belong to one player; `shared` keys belong to two players or more; `indistinguishablePlayers` hold at
least one shared key; `groups` says how many keys each group size has. `?label=iPhone` (or `iPad`,
`Android phone`, `other`) counts one label, and any other label is refused and never echoed. It never
answers a key, a label for one player, a player id or a name (`tests/hints-stats.test.ts`). It reads
the whole table, three rows a player at most: an operator's question, never a page's. On 30 October
2026 production held no key, so every count was 0. Read `?label=iPhone` first: more keys than phones
for each player suggests that Safari's noise splits one iPhone into several keys ("The device hint"
above, DECIDING rule 40).

The limit of that promise: the counts are exact, and the read-only door shows the label and the
player of each row. With few keys, the two together show which named players share a key (two names
under "iPad" at the door, and `shared: 1` for "iPad" here). Never join this answer with names from
`/api/admin/sql`, and never put both in one note. Whether the report hides a population of fewer
than five players is the owner's decision (DECIDING rule 40); until then the counts are exact.

**A backup on a laptop.** Download one night's file (`backups/<day>.json.gz`) from the private
backup repository, then `pnpm exec tsx scripts/restore-backup.ts <day>.json.gz` and
`PGLITE_DATA_DIR=.pglite-backup pnpm dev`. Every credential in it is replaced and the push
subscriptions are dropped, always; addresses, phone numbers and messenger ids are masked unless
`--keep-contacts`. The file and the folder are personal data, kept out of git by `.gitignore`. A
table that reached the backup's row cap is named in the file and turns the board's backup row yellow.

**The nightly history rebuild** (the owner's decision of 10 October 2026). A night that prunes an old
file with the contents API only adds a commit, so the old copies stayed in the history for ever. Now,
after the night's file is written and the old days are pruned, `runBackup` reads the default branch's
head, makes one new commit with the same tree and no parent ("backups as of <day>"; its body names the
commit it replaces), and forces the branch onto it. Every older commit is then unreachable, and GitHub
removes it at a time it does not give. Until then, anybody with access to the repository can still
read an old commit by its id. The prune keeps the cutoff day, so the folder holds 61 nights. That is
why /privacy says "about the last 60 days" and says that GitHub deletes the older copies later. The guards, each
proven in `tests/backup-history.test.ts`: no rebuild when tonight's write failed; the tree must be read
whole and hold nothing but night files under `backups/` (a README, LICENSE, `.gitignore` or
`.gitattributes` at the root is allowed, anything else means the token points at the wrong
repository), at most `BACKUP_MAX_FILES` (62) of them, and today's file, the very blob just written;
the branch must not move between the first read and a second read just before the update; and a
refused, failed or odd answer at any step stops before the update. A night that stops keeps the
history as it was, still reports the backup as done, and says why in `backup.history` and
`backup.historyReason` of the hourly job's answer and in its `[backup]` log line. The daily metrics
`backup_history_rebuilt` and `backup_history_kept` count the nights. The board's backup row names the
last rebuild and the last kept night. It turns yellow when the last rebuild is more than two days older
than the last backup, or when no rebuild exists. So it also sees a night that counts neither metric:
a run that the hourly job's 60 seconds stopped after `backup_done` and before the history step. The
next run answers "already" for that day and does not try again. A branch protection rule or ruleset
that blocks force pushes on that branch makes every night `github 422 at move the branch`. **To undo a
rebuild**, take the branch and the commit it pointed at before it. The log line names both
(`history rebuilt, <repo> <branch> moved from <old> to <new>; to undo, point <branch> back at <old>`).
`backup.historyFrom` in the job's answer and the body of the new commit also give `<old>`. The branch
is the repository's default branch, not always `main`:
`curl -s -H "Authorization: Bearer $BACKUP_GITHUB_TOKEN" https://api.github.com/repos/$BACKUP_GITHUB_REPO | grep default_branch`
shows it. Then, while GitHub still holds that commit, point the branch back with the backup token:
`curl -X PATCH -H "Authorization: Bearer $BACKUP_GITHUB_TOKEN" -d '{"sha":"<old>","force":true}' https://api.github.com/repos/$BACKUP_GITHUB_REPO/git/refs/heads/<branch>`.
Fix the cause before the next night, because the next rebuild cuts the history again.

**Bounces and complaints.** Resend's webhook (`/api/inbound/resend`, the same one that carries
mail to `claude@`) also sends `email.bounced` and `email.complained`. A hard bounce or a complaint
marks the address at once, three soft bounces mark it, and a marked address gets no more mail
(`sendEmail`), counts as unreachable (a match tells its player on Telegram or by push), shows on the
player's My matches and beside the name on the organiser's roster. A code the player asks for still
goes, and typing it back clears the mark; typing the address in again lifts a complaint or soft
bounces, not a hard one. The board's `email_marks` row turns yellow at 2% bounces or 0.1% complaints
of the month's mail, red at 4% or 0.3%. The webhook's event list is set in Resend (`GET/PATCH
https://api.resend.com/webhooks`); if it ever loses the two events, nothing is marked.

**Merging duplicate people.** `POST /api/admin/merge-players { into, from[], dryRun }` folds rows
through the same `mergePlayers` the app uses, behind `safeToMerge` (`src/lib/domain/dupes.ts`), which
refuses any pair two different people could be. Always `dryRun` first. A merge cannot be undone.
It moves every row that points at either person, read from the schema's foreign keys
(`playerReferences` in `src/lib/domain/merge.ts`), and refuses when both rows own a coach page. Before
23 September 2026 it moved only six tables and the delete took or blanked the rest; the four merges
of that morning ran on the old code.

**Checks and scripts** in `scripts/ops/`: `prodcheck.sh` (health, errors, services, open notes,
research desk, main CI, deploy), `wait_ci.sh <branch> <sha>`, `deploy-poll.sh <sha> <log>`. They
read `CRON_SECRET` (or `OPERATOR_TOKEN`) and `VERCEL_TOKEN` from the environment.

**State of play** is `ROADMAP.md`, not this file. A state of play written here on 12 September was
out of date within a day. Its open items for the owner on that day (the two pilot coaches, the
ten-minute coach setup test, the Phuket field test) have no later record. The texts for the assistant
directories are in `docs/launch/directories.md`.

## Security at a hundred real players

Decided 23 September 2026: no rotation and no hardening before a hundred real players. What is held
until then, by tests, so that day starts from a known place (`tests/security.test.ts`): every
handler under `/api/admin` asks for the operator's token on its first line, and the role the app
was built to run as, `kicksmash`, holds the grant and the policy on every table. Until migration
0075, 50 of those grants existed only in production, typed in by hand: a database rebuilt from
GitHub gave the role a policy on each table and no right to use it.

**What production holds that the repository does not** (checked 24 September 2026 through the
read-only door):

- **Default privileges.** A table that `postgres` creates in `public` is granted to `postgres`,
  `service_role` and `kicksmash` (everything) and to `kicksmash_agent` (select, insert, update),
  never to `anon` or `authenticated`. That was set by hand; no migration says so. `anon` and
  `authenticated` hold no privilege on any of the 59 tables, and every table has Row Level Security
  with the one policy for `kicksmash`.
- **`kicksmash_agent`.** A role that can log in, bypasses Row Level Security, and can read and write
  every table, sign-in tokens included. It was made on 16 September on Claude's advice, for a
  direct connection from a session that the container can never open; nothing has connected as it
  since. The owner keeps it (24 September 2026).
- **The Supabase MCP.** `.claude/settings.json` allows `execute_sql` and `apply_migration`, and the
  owner keeps those lines (24 September). They do not decide anything here: in this cloud the
  connector's tool permissions on claude.ai do, and they are set to ask. Keep them asking. Reads go
  through `/api/admin/sql`, and changes through a migration and the Migrate workflow.

**Supabase's Data API change of 30 October 2026** (new tables in `public` no longer granted to the
Data API by default) changes nothing for Kicksmash: the app never uses the Data API (no
supabase-js, no REST or GraphQL calls), every migration that adds a table grants it to `kicksmash`
(AGENTS.md rule 10), and `anon` and `authenticated` already reach no table. Do not add the
`anon`/`authenticated` grants that the announcement suggests: they would open tables that are
closed today.

The steps for that day, in this order. Each one that names a dashboard needs the owner's hands.

1. **The app's own database user.** Production's `DATABASE_URL` connects as `postgres`, which
   bypasses Row Level Security, so today the policies keep Supabase's Data API out and do not limit
   the app. To run as `kicksmash` instead:
   - give it a password (`alter role kicksmash login password '…'` in Supabase's SQL editor, the
     value from a password manager, never in a file or a chat),
   - `grant kicksmash_reader to kicksmash`, or the read-only door cannot `set role`,
   - set `AUTO_MIGRATE=false` on Vercel, because `kicksmash` cannot create tables and the Migrate
     workflow applies migrations anyway,
   - point `DATABASE_URL` on Vercel at the pooler with the user `kicksmash.<project ref>`, redeploy,
     and check `/api/health` and one query through `/api/admin/sql`.
   `/api/admin/cron` stores a secret in Vault and schedules jobs, which `kicksmash` may not do. Run
   it once as it is before the switch; after the switch it answers with the database's refusal.
2. **`CRON_SECRET`.** Make a new one (`openssl rand -base64 32`), set it on Vercel and in this
   environment's variables, redeploy, then `POST /api/admin/cron` so the scheduled jobs send the new
   one. Until that call, every job gets `unauthorized`, and the board's `pg_cron` row turns red.
3. **`RESEND_API_KEY`.** A new key in Resend (sending and reading), set on Vercel and here, then
   delete the old one in Resend.
4. **`VERCEL_TOKEN`.** A new token in Vercel's account settings, set here, then delete the old one.
5. **Who may call `/api/admin/*`.** The operator token, or a Vercel token that can read the project
   (`src/lib/api/secret.ts`). After step 4, decide whether the second door is still wanted.
