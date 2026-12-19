# Roadmap

What is built, and what comes next. The order follows the stakeholders in [docs/VISION.md](docs/VISION.md):
coaches, then players, then tournament organisers, then club operators. Every item here is a decision
for the owner before it is built, measured against [docs/DECIDING.md](docs/DECIDING.md).

The one number that says it works: **matches played per week**, across every channel and city.

## Built

Everything in this list is live. The README describes each in detail.

- **A match in one link.** `kicksma.sh/{code}`, no app, no account, no password. Four players, waitlist
  or hard close, atomic joins, reserved invites, activity feed, calendar invitations that update
  themselves, push reminders an hour before.
- **Cards in the chats where padel lives.** Telegram and Discord bots keep one card per match, edited in
  place, quiet by design: the card, a full line-up, the reminder, the result. One card algorithm with an
  adapter per channel (`src/lib/channels/`).
- **Tournaments.** Americano, mexicano and King of the Court, with live standings and an organiser who
  finalises. An Open repeats itself as a series.
- **Levels.** 0 to 7 in quarter steps, nudged by results, confirmed by whoever saw you play, drawn over
  time on a public passport and signed so it travels.
- **The coach's book.** A courtside assistant that answers students while the coach teaches: booking,
  moving and cancelling under the coach's own cutoff and late-pass rules, packages that count themselves,
  waitlists that refill a freed slot, the coach's own calendar and sheet. Setup is six taps — where they
  teach, how long a lesson runs, mornings or afternoons, the price and which of PromptPay and pay-at-the-club
  they accept, how they want to hear about it — and ends on the link they hand their students. That
  channel step is the one step a coach cannot walk past: Telegram, an email or this phone, at least one
  of whatever the deployment runs. It used to offer Telegram alone and escape through a button reading
  "Email me instead" that collected no address, so a coach could finish with nothing and run a book
  that never told them anything. Every lesson now reaches the coach's own calendar as well, as the
  same invitation the student has always had — one tap on a phone, where sharing a Google calendar
  with a service account cannot be done at all. Money is
  tracked, never processed: the student says they have paid, the coach confirms it, and unpaid warns
  rather than blocks. All of it works in Telegram as well as on the web: three taps set a book up —
  city, lesson length, when you teach — and after that every flow is buttons (see "The assistant as
  taps" below); the one-line grammar (`price 800`, `move anna fri 15`, `unpaid`) still works for a
  coach who likes it.
- **What a player wants, recorded.** "Tuesdays around two at Rawai", said once on their own page or
  as `/want tue 14 Rawai Padel` in the chat. A match that fits finds them within the hour, and a seat
  that opens goes to whoever asked for that hour before it goes to the crew or the club's regulars.
  Loose on purpose — a day or none, an hour or none, a court or a city — because a want that has to be
  exact is a booking, and bookings already work. It expires after a month and dies with the account.
- **A spot that opens finds somebody.** A dropout nobody was waiting for goes by push, once, to the
  crew's other members and to the players who play at that club — level-matched, capped, and only while
  there is still time to get to the court. A private match with no crew tells nobody.
- **What a club sees of the coaching on its courts.** Who teaches here and how many lessons they gave
  in the last seven days, on the club's own page. The club watches: no approval, no terms, no money,
  and nobody's student named. Two things had to be true first — a lesson now records where it happens,
  and a coach's clubs answer to the same slug a match and a club page use, so "warehaus" and
  "Warehaus" stopped being two different places.
- **Groups, venue boards, club pages.** A crew becomes a group with a weekly slot; a venue gets a board
  and a printable poster; a club claims its page, shows free courts from a feed it already has, and fills
  quiet hours from a weekly programme. A programme match reaches the club's recent players who switched "club matches" on, by push and
  email; the kind is off by default (decisions B and D, 9 October 2026), and everybody it was for
  finds it in their inbox (`mayEmailClubMatch` in `src/lib/notify.ts`).
- **Privacy and terms in full.** `/privacy` and `/terms` in three languages, operator "Kicksmash, Phuket,
  Thailand", the feedback form as the contact, Thailand's PDPA as the law. The figures on the page come
  from the constants that enforce them (`src/lib/legal.ts`), and `tests/legal.test.ts` checks the cookie
  names and the figures. Deleting an account now also unlinks Telegram, Discord and LINE and takes the
  public page down. Each night the backup repository's history is rebuilt with only the last sixty days,
  so a deleted account leaves the backups after about sixty days (the owner's decision of 10 October
  2026; `docs/OPERATING.md` has the guards and the way back).
- **Every padel club in Thailand and Singapore, listed.** 67 clubs from public sources — 40 in Thailand
  across eight provinces, 27 in Singapore — with the indoor and outdoor court split where a source said
  it, which is also the first capacity number the app has. Where two sources disagree the club's own
  page wins, and where nothing settles it the count stays null. A listing says who a club is and nothing
  about who runs it: it is nobody's claim, it never queues for approval, and it never counts as a club
  joining. When the real owner claims it, the listing becomes theirs and the file stops being the truth
  about it. A club people already play at keeps the slug their matches carry, so claiming "WAREHAUS.club"
  takes over `warehaus` rather than opening a second page with none of the history on it. The file is
  `data/clubs.json`, re-imported by one statement that only ever touches rows nobody has claimed.
  A club that opens next month will not be on the web for a while, but the first people to play there
  type its name into a match that week, so the owner's weekly digest names every court people used
  that Kicksmash does not list. That, and a club claiming its own page, are how the list grows.
- **Picking where you play.** The list answers before it is read: the courts you have used and the
  clubs you teach at, then the clubs in your own province, then the rest of your time zone, then
  everywhere else, under a heading per country and province. Six at rest, the whole directory once a
  letter is typed. Picking a club fills the map link and offers its courts as a list of numbers. A club owner picks their club from the same list
  rather than retyping its name, and a coach names where they teach from it. Whatever is picked lands
  on the club's own page — "WAREHAUS.club" is the club at `warehaus`, not a second page made from its
  name — and that holds wherever a venue is written, the chats and the API included.

- **Leaving a coach.** A coach's door on My matches ("Book more · Ricardo") comes from their student
  list, so until now only the coach could take it away: a player who took one lesson and moved on
  carried that door for good. It is one line at the bottom of the coach's own page now. The row stays,
  so the lessons taken and anything still owed stay on the coach's book — leaving does not take a debt
  off their screen — and the coach sees "Left" rather than a student who quietly vanished. A lesson
  still to come refuses it, the same rule a coach meets when closing a book, and coming back is the
  same two taps as joining was.

- **The desk reaches the person, and the directory keeps its word.** A note from the in-app form
  carried only a player id, so the one sentence DECIDING.md promises — what changed — reached nobody:
  Erik's two notes were fixed and he never heard. The desk now reaches a player the way every lesson
  notice does, Telegram first, then email, then this device. When the assessor's daily budget is spent
  the owner's Telegram says the note is queued for the next session, which reads the desk first,
  rather than "no analysis". And a coach with no lesson in sixty days leaves the public directory and
  the club page's coach list by the same rule that took their door off a student's screen; their page
  still opens by link and stays in the sitemap, and the first lesson they book puts them back.

- **The coach can see money.** Erik's test: Alicia booked, said she paid, and the coach's screens
  showed none of it — "no package" on the lesson, "Owes 3000 THB" on the student with no tap under it,
  and the "says paid" notice already scrolled away. Every lesson with a price now carries it on the
  coach's row: not paid, says paid, or paid, with **Mark paid** beside it, and the students screen
  lists each unpaid lesson under the figure it adds up to. A student can attach the bank slip every
  Thai banking app produces; attaching it is the claim, and the coach opens it from the row. A
  student picks how many are coming when the coach has group prices, and sees what each pays. And
  "on me" over "I already paid" — the one collision that costs a friendship — is refused when the
  coach marked it paid, and asked once when the student merely says so.

- **Eight things Erik tripped on, fixed on the screen they happened on.** A no-show tapped by accident,
  or to see what the button does, or on a student who was only late, has **They came after all** on
  the same row; the lesson goes back to done and keeps its package lesson and its price. Pausing a
  student dimmed the whole row, so "Resume bookings" read as a disabled button: the dimming sits on
  the text now and the resume button is the dark one. The student's name on the book opens their row
  on the students screen. "Who runs your lessons with you" became a folded question, "Does someone
  else take your bookings?", with a lead that says who the helper is and what they can do. The one
  true sentence under "Your calendar" reads as body text, and every rem on a desk over 1280px is a
  point larger. A coach changes what a lesson or a package costs — a tip, a rounding, a weekend at
  double rate — with ✎ on the row. And "More" is gone: the three other screens are three buttons
  above the book, and the link, the share buttons and the QR live on the students screen, where a
  student is added.

- **Benji's card, in the book.** A coach's price card at the desk says 60 and 90 minutes, each with a
  price for one and for a pair; ten-lesson packages for one or for two; and 300 more for a lesson
  outside working hours. Every line of it is sayable now, in the setup walk behind three one-line
  folds and in settings, and the book charges it: a second lesson length with its own two prices,
  which a student picks with the free times of that length; an extra outside the weekly hours, added
  to a request the coach said yes to, an hour they opened, or a package lesson, which then owes just
  the extra; and up to three packages on the coach's page, which a student takes with one tap — the
  package starts unpaid at the offer's price, the coach hears, and the student sees the figure and the
  ways to pay on the same screen. A pair package books pairs. Prices stay what each person pays; the
  screen shows what the pair pays together beside it, because that is the number on the card.

- **The assistant as taps.** Padel players do not type `anna fri 15 90`, and the owner said so. Every
  flow in the Telegram chat is buttons now, for the coach and for the student, without leaving the
  app: book (who, how long, which day, what time, how many), cancel with one question first, move
  (which lesson, which day, which free time), block a day or one of its hours, a card per lesson
  with no-show and its undo, on me, and paid; students with a card each, a package started from the coach's own offers with one tap,
  the money with a paid button on every open figure, and the rules as buttons with the value in
  force marked. A student books, moves, cancels, pays, takes a package, waits for a spot that week,
  or asks the coach for an hour outside the grid. Stateless like the setup walk: each button carries
  what has been chosen so far, packed into Telegram's 64 bytes. Numbers are a keypad in the chat
  (the digits, ⌫, ✓), so a price, the pair price, the second length and its prices, the extra outside
  the hours, a PromptPay number and a package's price are all taps; an hour the grid does not offer
  is the hour as a button and then the quarter; the packages on the coach's page are listed, removed
  and added in the chat. The one typed thing left is a new student's name, as a forced reply whose
  prompt carries its own context. The one-line grammar stays for a coach who likes it.

- **The month as a file.** A coach's accountant wants a line per student, not a chat. The monthly
  wrap now carries `statement-<month>.csv`: each student's lessons done, no-shows, late cancellations
  counted, lessons on the house, what the lessons and the packages of the month came to and how much
  of that is paid, and a totals line, in the coach's language. The same file is on the students
  screen for this month and last month (`/coach/statement.csv?month=`), and in the chat under 💰
  Money as two buttons that send the month as text. Comped lessons count as done and owe nothing; a
  package counts in the month it was started, at the price agreed.

- **The serious tournament, step 1: entries.** The second engine beside the rotation engine, the one
  Thailand's series and FIP run. A competition (`/t/<slug>`) has days, a place, an entry note (the
  fee and the ways to pay, as text; money never moves through us) and categories: Pro, Amateur,
  Mixed, Senior, or a level band, each with a field of 8, 16 or 32 pairs. Pairs enter a category;
  a player enters at most two categories in one competition, once each; a full category takes the
  pair on its waiting list, and a withdrawal moves the first waiting pair up and tells them. A
  partner is entered by name and confirms the spot by link, signed in or by typing their name; the
  placeholder folds into their account. The organiser's desk (`/t/<slug>/manage`) opens and closes
  entries, adds categories, enters a pair by two names whatever their levels say, marks paid, and
  hears of every entry on the channel they have.

- **The serious tournament, step 2: the draw.** Made whole from the field: a qualifying knockout for
  the spots past the direct entries, groups of four or five filled snake-wise by seed with the top
  two through, a knockout seeded so the top two meet last with byes for the top seeds, and a
  consolation draw for the rest (or, in a straight knockout, for the first-round losers). Scoring is
  set per phase (one set to six with a tie-break, a super set to nine, two sets and a super tie-break,
  best of three) and a score is checked against the rule of its round. The organiser makes the draw,
  looks at it, redraws or publishes; every player hears where they start. A score comes from the
  organiser or from a player of either pair, on the page, and is correctable until the next match
  built on it has one; a walkover is one tap. Group tables (wins, head-to-head, sets, games), the
  rounds by name, the champions.

- **The serious tournament, step 3: courts and times.** The organiser names the courts and the day's
  window; one button gives every match of every drawn category a court and a time — the groups
  first, a rest between a pair's matches, a round after the round it is built on, the finals last,
  never one player on two courts across categories, played matches keeping their slot. Every player
  hears their own list on the channel they have; a match moved by the organiser tells both pairs;
  fifteen minutes before a match, both pairs hear the court (the five-minute push job). The order of
  play, by day and time with the court, is on the page for the desk and the players. On a weekend of
  more than one day, the groups and the qualifying play first and the knockout after them, main draw
  and consolation, starts on the last day (24 September 2026; before, the final fell on Saturday at
  18:00). A knockout-only category fills from the first day, and the line gives way when the last
  day has no room for the knockout. A match that finds no room is counted, and the organiser reads
  how many under the button.

- **The serious tournament, step 4: live.** The club's screen (`/t/<slug>/tv`): each court's match
  now and next in big type, the latest results, the champions, asked again every thirty seconds.
  The page itself asks again every minute during the days of play, so the tables and the brackets
  move with the scores. A player answers the "in 15 minutes" or "your match moved" notice in
  Telegram with the score, "6-4 3-6 10-8", and it lands on that match — the notice carries the
  match as its last line, read before the general score reader; a wrong score is refused with the
  round's rule, somebody else's match with "not yours". When a category's final is in, every
  player on the podium (champions, finalists, both semi-final losers) gets the moment once, with
  its own page, and hears it.

- **The serious tournament, step 5: the big-event extras.** A stream link on a match (the
  organiser pastes YouTube, Twitch or Facebook Live; the page and the club's screen show "Watch
  live"); the desk's check-in mark on a pair; the lucky loser — a pair out of a made draw is
  replaced by the first pair waiting in every match still to play, with nobody waiting the other
  side walks through, played results stand; the results as a file (`/t/<slug>/results.csv`); and a
  ranking across the editions that share a series tag (`/t/series/<tag>`): points for the round
  reached in every finished category, both players of the pair, a bonus for the consolation winner.
  With this the serious tournament of the vision is built end to end.

- **The player's door in Telegram.** A coach and a student had buttons; a player had a help text
  with commands in it. Now every player gets six buttons under the text field on /start: find a
  match, my matches, new match, when I want to play, coach me, help. The games list asks for the
  city with buttons when the chat's city is not known; "when I want to play" is a day, an hour and
  a place as taps, and the want is on record. Three links open the bot on the right door with one
  tap: a coach's student invite (beside the web link on the students screen), a tournament
  partner's claim (under the web link the entrant gets), and a "Get this on Telegram" line at the
  foot of every email to a player who has no Telegram yet, which binds their account when tapped.
  Someone whose coach or student days are over gets the player's keyboard, not an empty one.

- **The inside of the bot, after the door.** The card in the chats speaks Spanish as well as English
  and Russian: every string of it, on Telegram, Discord and LINE, and `/lang es` sets it. A match with
  a map link carries a Map button under its card. The serious tournament is in the chat: a
  Tournaments button lists the open competitions, one tap opens the competition's card with its
  categories and counts, another opens a category's door, the partner's name typed in reply enters
  the pair, and the partner's one-tap claim link comes straight back. The coach's setup in the chat
  goes on past the hours where it used to stop: the price on the keypad, then how students pay —
  a PromptPay number on the keypad, "at the club" in one tap, or later. What a student owes comes to
  them as the coach's PromptPay QR with that sum in it, sent as a photo under the Pay tap, with
  "I paid" under it.

- **Doors for the organiser and the club.** The landing page had links for the informal organiser
  and the coach; the serious organiser and the club owner arrived and saw only the match form.
  Two more links now sit under those two: the tournaments, and the club page with the claim. The
  header carries a small More menu for everyone with Coaches, Clubs and Tournaments; the role
  doors sit outside it as before. A club sets its indoor and outdoor courts beside the total, on
  the claim and on the manage page; the club page and the API say "4 courts · 3 indoor · 1 outdoor".
  Court names and numbers wait for the courts model (item 4 below).

- **The club's walk.** The claim was one screen of eleven fields. It is three steps now, like the
  coach's: the club (name, city, map), the courts and the hours (total, indoor, outdoor, opening
  hours, a line about the club), the links (booking page, website), and the claim itself on the last
  button. Done, the screen carries what makes the page work from day one: the manage link, the
  poster to print for the courts, and the week to fill with the socials that repeat. The check by
  the owner is unchanged.

- **The courts model, first half.** A club's courts are rows now (`club_courts`, migration 0057):
  a name, a number read from the name, indoor or outdoor. The manage page has the editor: number
  them in one tap from the count, rename, mark, save as a set; the three counts on the club follow
  the rows, so the badge, the API and the picker read one column each and never join the table.
  The club page lists the courts; the API carries their names; a match created at the club picks
  a court by its real name instead of 1…n, and the club's day view names the court each match is
  on. The second half is the entry below.

- **The courts model, second half: capacity.** A club's day (`/v/<slug>`) is a grid of the club's
  own courts: one row for each court, the matches and the lessons on it, and "3 of 6 courts busy"
  above. `clubBusy` reads both kinds in one window and `courtDay` lays them out in the club's own
  order, with a last row for whatever named no court — so nothing is hidden and nothing is guessed.
  A lesson carries a court since migration 0066: the coach answers "Court you teach on" once, on
  their settings screen, and each lesson booked after that copies the answer. Only for a coach who
  names one club, which is the rule `venue_slug` already follows, because a court name without a
  club says nothing, and a club reading somebody else's court as busy is worse than a club reading
  none. The court is the coach's own answer and never an inference. A club still reads no student's
  name off its own day. What is left of item 4 is the hold.

- **The coach's screens say what they do.** Erik's first pass through the coach walk found match
  wording living inside it: "calendar invite on its way" and "email me when the line-up changes" on
  the channel step, "remind me 1 hour before each match" on the push switch, and "This phone" on a
  desk. Each was a shared component carrying another screen's promise. The walk now asks the notice
  hours — how close to the hour a student may still book — because that is personal and used to be
  found in settings weeks later. Settings now carry every price the walk asked, say what a second
  club does to the club page, and the calendar section leads with the one thing already true: every
  lesson reaches the coach's calendar by email. Sharing a Google calendar is a fold with its benefit
  as the title. "at Warehaus" on a coach's page is the door to the club's page, which lists its
  coaches and its open matches.

- **An hour outside the week.** The weekly template says what a normal week looks like, and a block
  already took one hour of one date back. Now a coach can add one the same way: type a time on their
  book and open it, and that Sunday evening is bookable without anybody else's Sunday moving. It
  undoes to whatever the template says. A block still wins, because taking an hour back is the
  stronger word.

- **What a lesson costs, and giving one away.** A coach sells one-off lessons or only packages, and
  says so with a switch rather than by leaving a field empty. Behind one line, "I also teach pairs and
  groups" asks three more prices: **what each person pays** at two, three and four, never the court
  total, so the book keeps one debt per student and nobody divides 1200 by three. An unset size falls
  back to the next smaller one, so a coach who set a single number keeps working. The first late
  cancellation on a package being on the house is a switch in the walk now, not a field in settings.
  And a coach can put a lesson **on me** — late, or simply warm: a package lesson goes back to the
  package, a priced one is zeroed, and the reason reaches the student, because a gift nobody is told
  about is just a number that changed.

- **The booking screen reads right.** Three faults that made correct data look like a broken page.
  Taken hours were appended after the free ones, so a booked 16:00 sat to the right of a free 19:00.
  The chosen day was stored once, and booking the last hour of a day took that day out of the list —
  leaving "Free times on" with no day after it and no hours under it. And the waiting-list button's
  label is a sentence, which ran off both edges of a phone. The coach's week now sits under their
  name as well ("Teaches 07:00–12:00, 15:00–20:00"), so a day that is not offered reads as a day that
  is closed rather than a page that failed.

- **A coach who goes quiet.** The other half of the same door. A coach rarely says "I quit": they
  stop answering, and their page and their button stay live for every student they ever taught. So
  a coach with no lesson in sixty days — none taught, none booked ahead — drops off the student's
  screen on their own. The coach's page still opens and the student keeps every lesson in their
  history: only the button that reaches nobody goes. Nothing is set and nothing is undone, so the
  first lesson the coach books brings the door straight back.

- **Getting back to your own matches.** A browser that has never seen you shows a name field, and
  under it one line: "Have you used Kicksmash before?" It opens in place to the email you gave (a
  6-digit code) or the Telegram account you signed in with. Shut by default, so it takes nothing from
  the one thing that page is for. The same block, open, is what My matches shows a signed-out visitor.

- **Open by default.** A public REST API with OpenAPI, an MCP server any assistant adds by URL, instant
  keys, signed webhooks, `llms.txt`, calendar feeds, npm packages, embeds and oEmbed. Data CC BY 4.0.
- **Three languages** with their own URLs, and pages that rank.
- **It runs itself.** A fact log behind every view, a listening desk, answer pages, a feedback door that
  reaches the owner with a verdict, production errors reported at first sight, nightly backups, an uptime
  probe and a service board against the free-tier ceilings.

- **Five walks, and what they changed (20 September 2026).** A player, a coach, a student, an
  organiser and a club owner walked in from the landing page as themselves, on a phone, against a
  production build; `docs/JOURNEYS.md` is the record — the steps, the frustrations, the moments that
  landed. Fixed the same day: the organiser's one tap that puts a match on its venue's board from the
  match page (the switch was three taps down in More options); the language toggle as one pill on a
  phone, so the brand no longer reads "Kick…"; the empty card on My matches where a phone cannot do
  push; the founding badge's city from the coach's clubs rather than the time zone (Bangkok and Phuket
  share one); "Number them" on the courts editor keeping the indoor and outdoor split typed on the
  claim; the pending club's page and poster open to its claimant rather than "not found"; desk
  entries at a tournament no longer marked "not confirmed yet"; the tournament buttons centred on a
  laptop. What the walks put on the list is item 3 under Next.

- **The claim's check, and a club anywhere (20 September 2026).** A claim used to be a name and a
  tap: anybody could ask, and the owner's Approve was the whole review, with nothing to go on but the
  links. The claim now ends on a fourth step, "You": the role at the club and a work contact. A work
  email at the club's own domain gets a 6-digit code on the spot and the claim confirms itself; a
  phone number or a public mailbox the owner checks by hand, and the Telegram message says which case
  it is. The claimant hears the decision where they are (Telegram, else email, else push). Nothing of
  a pending claim shows to anybody but its claimant. The city was a list of two; it is a place typed
  as a person there would name it, with the country beside it (guessed from the browser's zone, named
  in the reader's language), so a club in Kuala Lumpur or Moscow claims its page like one in Phuket,
  and `/clubs` lists it under its country. Also that day: the header's doors read "My matches",
  "My assistant", "My club", "My series", so "Club" beside "Clubs" stops meaning two things; the free
  courts line on the manage page says where to share the calendar and opens it; the landing page's
  four doors are tiles with a name and one line each, not four links at the foot of the page.

- **The five things the walks put on the list, built (20 September 2026, migration 0059).** The
  organiser's desk opens on "how a weekend runs": entries, the draw, courts and times, live, results,
  each a link to where it happens, the done ones ticked, the next one lit, one line under the row
  saying what it takes. A city's coach list carries "I want a coach": a level and a few words on
  when, one row per person per city (`coach_wants`), counted on the coaches' door, told to the first
  coach who lists there and telling them, expired after three months. The level sits one tap from the
  match form behind its own chip, presets still folded (rule 1), so "looking for a fourth" carries the
  one fact the fourth needs. The coach's channel step names LINE and WhatsApp as built and waiting on
  their accounts, and says an email read later works meanwhile. On a phone under 380 px with one role
  door out, the brand's mark stands alone rather than "Kick…".

- **The americano generator, end to end (20 September 2026).** "Run it live" used to hand over a
  count and nothing else: the person landed on a page headed "Set up a match in 10 seconds", which
  reads as a tap that did nothing, and the eight names they had just typed were gone. The names now
  travel with the tap and take reserved spots with invite links (`seatNames`, capped at 24 carried);
  the page says "Your americano, live" and lists who came with it; the link carries `s=gen` so the
  door can be counted at last; a pasted list is capped at 64 names, which stops a 200-name paste
  freezing the browser; and both generator pages carry the feedback door they never had.

- **The owner's nine answers (20 September 2026).** Asked one by one, with the case for and against
  each. A claim whose work email is confirmed by the code goes live at once; the owner's first message
  is edited to say so and loses its buttons, a second one carries Reject. Ten founding places in every
  city: a city with a page by its slug, any other by its country and the place as typed, so Kuala
  Lumpur and kuala lumpur are one place and Penang is another. The count on a city's coaches door
  shows from three people up. A coach want lives ninety days, one listing tells twenty, and a person
  hears about one coach every three days at most. The level presets stay folded behind the chip. The
  chat's setup-done message keeps the bare page link and adds the line that points to the invite link
  on the students screen. The public mail domains never get a code; a Facebook or Instagram website
  is named as such on the owner's message, with the website as a button. The Russian and Spanish text
  ships as written, to be read by the first coaches who use it.

- **Social tournaments score by games too (20 September 2026, migration 0060).** "First to 4 games"
  beside points per match, the owner's note: one select, "Score by", on the create form and the
  panel (free, 16/21/24/32 points, first to 4/6/8 games). A games match is a race: a side wins at N
  and the other has fewer, both sides typed, a 3–2 the bell stopped still a win; the table then ranks
  by matches won, then games difference. Editions of a series and "play again" carry it; the API
  takes `gamesTo`.

- **A player finds a coach (20 September 2026, migration 0061).** A player who wanted a lesson in
  Phuket met the coaches' own sales page at `/coaches`, three cards that read alike, and a wall that
  said "Ask to become a student". Three things changed. `/coaches` is the player's directory now, the
  visitor's city first, and the coach's front door moved to `/coaches/join`, one line at the foot.
  Each card carries what somebody chooses between: the price for one person, the first free hour, the
  levels the coach teaches, the clubs and the languages. And a coach can switch "anyone can book" on:
  the booking is the joining, so a stranger picks a free hour, types a name and is on the list from
  that moment. The coach's hours, notice and cancellation rule do not change, and a paused student is
  still refused. A whole list reads its diary in three queries, not three per coach.

- **A first booking the coach answers, and a list they will not take (21 September 2026, migration
  0062).** "Anyone can book" put a stranger on the coach's list the moment they picked an hour, which
  is right for some coaches and not for others. A second line under it now reads "I answer a first
  booking myself". With it on, somebody the coach never taught picks a time and the coach says yes or
  no; the yes books the lesson and puts them on the list. It reuses the request a time outside the
  week already makes, so the coach answers it in the same place, on the web or in the chat. Anybody
  who was on the list before books straight through, and never meets the question again. Beside it,
  the coach can block a person: no booking, no asking, and the student link stops working for them.
  The row stays, so the lessons they took and anything they owe stay on the book.

- **What a player judges a coach on (21 September 2026).** A stakeholder audit walked six people
  through the live site. Both students reached the booking button in two taps and neither could
  decide: the card said the price was on the coach's page and the page had no price, it named a free
  hour for a coach whose page showed a stranger no hours at all, and no coach had a face, a sentence
  of their own, or anything to show the three listings were not test rows. The price slot now holds
  a number or nothing, and takes the hour out of the cheapest package where that is all a coach
  sells. A free hour is named only for a coach somebody can actually book. Each card carries the
  coach's photo, their own line, and the one thing they cannot write: the day they arrived and the
  lessons they have really given, once there are enough to mean anything. The coach's settings
  screen names what is missing while they are listed without it. Reviews are deliberately not built:
  they need moderation and a dispute path, and with four lessons ever they would show nothing.
  Separately, "everything stays free for them" on the coach's door said free was for the first ten,
  which is the loudest objection in this market printed back at the reader on the page that answers
  it. Free is unconditional now; the badge is the scarce thing.

- **The clubs that were there all along, and three cuts in the organiser's way (21 September 2026).**
  The audit's club owner spent seven of his ten minutes proving an absence: no search box anywhere
  on the site, `/clubs` telling him no club had claimed a page, and every URL he guessed a 404. The
  database held sixty-six clubs with names, provinces, court counts and websites (no booking link: one
  read of production on 10 October 2026 found none; the directory's import now carries them), and every
  page hid all of it behind a claim nobody had made. A listed club now shows what we know, says
  plainly that Kicksmash listed it from public sources and that the club does not manage the page,
  and carries both doors: the one that makes it theirs and the one that says something is wrong.
  They are in the city pages and the sitemap. `/clubs/{slug}` lands on the club's page, and `/clubs`
  has a search box that works without JavaScript. For the organiser: the time zone control put the
  zones you are likely to want above the other four hundred, and the create form takes the players
  you already have, so the link that goes to the group asks for the one seat that is really open
  instead of three.

- **Migrations reach production without a session (22 September 2026).** The Migrate workflow
  applies a migration when it reaches `main`, and nobody types SQL into production any more. It took
  seven runs to prove, and `docs/MIGRATIONS.md` records what each one taught.

- **The way back in, where people land, and a club's day court by court (22–23 September 2026).**
  The restore by email or Telegram sits on the screen every shared link opens and on the landing
  page, where it was broken. A lesson names its court (`lessons.court`, copied from the
  coach), and a club's day shows matches and lessons court by court. The card the crew will see
  fills in while the match is typed. A match that never happened can say so, and `/feedback` works
  on its own in the chat.

- **A match tells everybody it can reach (23 September 2026).** Every player with an address or a
  channel hears about a match, and the tap that cancels one answers on the screen.

- **One person, one row (23 September 2026).** The rule for when two rows are one person
  (`safeToMerge`: a shared address, a shared Telegram account, or the same name where at most one
  side can be reached) and the operator's door that applies it. The owner approved each rule with
  its cost. The match page now recognises a name that is already in the match before it makes a
  second one. Four merges took production from 56 rows to 48.

- **The operator's read-only window (23 September 2026, migrations 0067 and 0068).**
  `/api/admin/sql` answers one select as a role that can read no token, manage code or push key.
  It answered "0" to every count until migration 0068, because of Row Level Security; a test now
  counts rows through it.

- **Kicksmash is built by the players on it (23 September 2026).** The feedback card says so, and
  counts the notes that became part of the app once there are three.

- **Everything rebuildable from GitHub, and a session that starts in step (23 September 2026,
  migration 0069).** The three scheduled jobs (hourly, the five-minute push, the ten-minute calendar
  sync) lived only in the database, typed by hand with the operator secret in their text. They are
  in the repository now, and each reads the secret from Supabase Vault when it runs; one operator
  call gives a new database the secret, and the same call follows a rotation. The nightly backup
  gained a loader: one night's file into a local database with every credential replaced, push
  subscriptions dropped and contacts masked, and the backup now says when a table filled its row
  cap instead of stopping there quietly. A session now opens by saying whether its copy is behind
  `main`, installing what is missing, and naming any operator variable that is not set.

- **A merge loses nothing (23 September 2026, migration 0070).** `mergePlayers` moved six tables by
  hand and let the delete take or blank the rest, so a restore by code could drop a student from a
  coach's list with their packages, and one of the day's four merges cut Erik's question off from
  him. It now moves every column that points at a player, read from the schema, and refuses two
  coach pages.

- **Ideas that became the app, a quieter coach setup, and last match's photo on the first page
  (23 September 2026, migrations 0071 and 0072).** `/built` lists what players' notes changed, one
  line each, written by whoever shipped it: never the note's words, because a note can be crude, a
  joke or malicious, and at first no name (see below). The feedback card's count links to it. The
  coach setup lost its help sentences where the choices already say it, after "too much text, I
  don't want to read all that". The card on the first page, which fills in as a match is typed, now
  sits on the photo of the viewer's last match, served from `/{code}/photo`.

- **An address that stops working stops being written to (23 September 2026, migrations 0073 and
  0074).** Resend's bounces and complaints arrive on the signed webhook that already carried mail to
  `claude@`. A hard bounce or a complaint marks the address at once, three soft bounces mark it; a
  marked address gets no more mail, the match tells its owner on Telegram or by push instead, the
  player reads it on My matches and the organiser beside the name. A code the player asks for still
  goes, and arriving clears the mark. The service board watches the two rates mail providers judge
  a sender by.

- **The switch to the app's own database role starts from a known place (23 September 2026,
  migration 0075).** The role `kicksmash` had a policy on every table, but for 50 of them the grant
  that lets it use the table existed only in production, typed in by hand. The grant is in the
  repository now, a test fails on any table the role cannot use and on any operator route that does
  work before it checks the token, and the day's steps are written down.

- **A first name beside each idea on `/built` (23 September 2026, migrations 0076 to 0078).** The
  owner asked for it the same day. The name is the player's name on Kicksmash, the one a match page
  already shows, stored when the note ships; never what the note typed. The desk can hide it for a
  test user or a name unfit for a public page. The same change stops Resend's test addresses from
  marking anything: one test bounce had turned the service board's bounce row yellow.

- **A tournament weekend rehearsed, and what a real one would have tripped on (24 September 2026).**
  26 pairs in two categories, four courts, two days, played through on phones as the organiser and
  the players. The score form now names the pair whose games come first and says who wins before
  the save: a player listed second typed his own games first and gave the match away. A player's
  own matches come first on the page, with the court, the time, the result from their side and the
  score form; they had been seven screens down. A knockout side says where it comes from ("Winner of
  group A") instead of "to be decided". The desk says "Change the score" on a match that has one,
  its pair rows are a third of the height, and the partner's link goes to WhatsApp or Telegram in
  one tap. When every category has its champions and nothing is left to play, the page and the
  club's screen lead with them. The card on the first page says it is a preview, and a page from
  before a deploy reloads once instead of showing an error.

- **The card left the first page (24 September 2026).** The owner's rule: the first page is the
  ten-second match and nothing else. The card with the court photo exists to be shared in chats and
  on socials, and the moment for that is right after the match, when every player sees it; it may
  also be shown where the features are listed, never in the create flow. It had been added on 23
  September from a note (Erik, 20 September) and sat between the name and the time, repeating the
  form; `docs/DECIDING.md` rule 1 already said no. The landing page lost a database query with it,
  and `/{code}/photo`, which only it used, is gone. The result card itself is unchanged at
  `/{code}/card`, with the photo, the share buttons and the story picture.
- **The nudge becomes the result card (24 September 2026).** The owner: "when one of the players
  enters the result, the score nudge received by all the other players changes into a result card.
  Changing is not an additional message." In Telegram the nudge is now the card still waiting for its
  score (the two pairs, or the four names, and empty sets), and the first answer, from any screen,
  swaps its picture for the result with the winners and one button to the card's page. A court photo
  added later reaches the same message, and so does a corrected score. The morning's nudge replaces
  the evening's, so a chat never holds a live "how did it go?" beside the result. Push and email get
  nothing more: neither can be edited, and a WhatsApp group gets the card by hand. For that hand, the
  match page now shows the card under the score, with the court photo button and WhatsApp, Telegram
  and the phone's own share one tap away. `docs/DECIDING.md` rules 5, 16 and 18 say it; rule 16 also
  stopped saying "exactly once", which had not been true since the morning nudge shipped.
- **Rows nobody will miss go after 14 days (24 September 2026).** Identity is a cookie, so every
  browser that types a name becomes a player row, and the 21 September walks alone left 25. The
  owner chose a daily job over a one-off purge: a row goes when it has no contact, no public
  profile, nothing pointing at it, and is 14 days old; a coach page on which no lesson was ever
  booked goes with it, a note on the feedback desk keeps it. The keep list is read from the schema,
  the same one a merge moves, so a new table keeps a row without anybody remembering to. The first
  run removes one row (Anna, 9 September), and cath's empty coach page once it is 14 days old;
  Tbone follows on 2 October and the 25 walk rows on 5 October. Five names in Jakob's tournament
  of 4 September have seats and matches, so they stay.
- **The same name, one side proved (24 September 2026).** A second browser makes a second row, and
  the matches played from it never reached the person's own list. The owner chose how far a name may
  carry a merge (option A). When somebody proves who they are, by a code from their address or by
  linking Telegram, a row of the same name that nobody can reach is folded in automatically if the
  two also share a match, an organiser or a club. Otherwise My matches asks "Are these yours?" and
  shows those matches (the day, the club, who else played), with "Yes, these are mine" and "Not me";
  "Not me" is remembered in that browser only. A row that is a member of a group that asks to join
  needs the shared context for that answer too (the owner, 10 October 2026: "Need a shared match
  first"); without it the card says so and offers only "Not me". A row that created a crew or is an
  admin of one is never merged by name, shared match or not, in any crew (the owner, 11 October 2026:
  "No admin role by name alone"; the reading with a played shared match waits for the owner). A row with an address, a phone,
  a chat account or a push subscription is never merged by name. A merge now also moves the
  person's wants, which point at a player without a foreign key and were left behind on the folded
  row until now.
- **Three players can score from Telegram (24 September 2026).** Erik's note of 15 September (match
  9wjp): with three players seated, the nudge's 🏁 said "the result needs four players", and a bare
  "6-4 6-3" in reply said "tap 🏁 on the card first", while the web took the score from three. Two of
  the three scored matches in production had three players. Where the chat cannot finish the result
  (fewer than four seated, or pairs nobody has set), the 🏁 on the nudge and those two answers in the
  player's own chat now carry one button to the match page's score form, already signed in through
  the Mini App: the direct link when the app exists in BotFather, else a web_app button on `/tg`,
  which every deployment with Telegram has. The button never carries a personal link, because a
  forwarded message keeps its buttons. A group gets the sentence alone.
- **The coach card tells the truth (25 September 2026).** The owner: "Improve the coach card." A
  coach who confirms every new student had "⚡ Book without asking" on the card; the card now says
  "New students ask first" and names no free hour. Both listed coaches had no Telegram, no email
  and no push device, and ricardo's page still promised "ricardo confirms it — usually the same
  day". A coach nobody can reach stays listed, but the card and the page say "Not taking bookings
  yet", and a new student's booking or ask is refused on every channel (web, API, MCP, Telegram).
  The coach's own invite link still works. The coach sees on their own page why, and where to add a
  channel. The student link now shares a ready message in one tap: "Book your padel lessons with me
  here…". The end of the setup used to share the message meant for other coaches.
- **Banter: the crew's own facts, where the crew already looks (25 September 2026, migrations 0079
  and 0080).** The owner: "Statistics could be fun, ie. calling out someone for pulling out last
  minute for the third time, or winning 3 matches in a row and giving them a sarcastic pat on the
  back in the group together with the result card." Option A: facts only, from the players' own
  matches. Three or more wins in a row, counting the match just scored, is one line on the group's
  result post, on the result card in each player's chat, on the card's page and on the picture itself,
  so it travels when the picture is forwarded. A third late pull-out in 90 days (leaving within 24
  hours of the start) is one line on the match's card while the spot it opened is open: an edit, never
  a new message. Several lines per fact in each of the three languages, chosen by the match code,
  first names only (`src/lib/domain/banter.ts`). Nothing reaches a profile, a board, a ranking,
  `/built`, the API or the MCP. The organiser switches it off, and on again, with one tap in the
  organiser's tools on the match page (`players.banter`, on by default). An exit now records its own
  moment and whether it came from the waitlist, and a partial index (`activity_left_idx`) keeps the
  90-day count one small read.
- **WAREHAUS.club is back on the club lists (25 September 2026, migration 0081).** The owner:
  "warehaus is where erik plays and he is using it to test the app." Erik's test claim of 20 September
  wrote over the directory's row, and the refusal twenty minutes later hid it, so the club with the
  most matches fell off `/clubs`, the Phuket page, the venue picker and the claim form. The same
  afternoon a tournament typed as "WAREHAUS.club" landed on a second slug, `warehaus-club`, because a
  refused row no longer answers to its name. A refusal about the claimant (not confirmed, somebody
  else runs it, or no reason) now hands a directory listing back exactly as `data/clubs.json` has it:
  nothing the claimant typed stays, the courts and the week the claim set go with it, and the manage
  link is new, so the refused claimant can no longer edit the page. "Not a club" and "duplicate" still
  take the page down. Migration 0081 does the same for Warehaus's row; the five indoor courts the claim
  typed go too, because no public source says so. The `warehaus-club` tournament stays where it is.
- **A free court reaches the player who asked for that hour (25 September 2026).** The club's promise in
  `docs/VISION.md` is an off-peak court hour filled from Kicksmash. A live club's feed of free courts
  and a player's want ("Tuesdays around two at Rawai") existed side by side and never met. Now, when
  the feed shows a court free two to six hours ahead at the club a want names, on its day and inside
  its hours, the player hears once on the channel they have: Telegram with one button that opens the
  match form at that club, day, hour and zone (listed on the club's board), else email, else push.
  Nothing is sent for an hour a match at the club already fills, or to somebody already playing there
  that day. A want hears at most once in six hours, the cooldown it shares with the match notices, so
  no want hears about the same court twice, and it hears about one court a day; one hourly run sends
  at most twenty. No table and no column. No club in production shares a feed on 25 September, so nobody hears anything until one
  does; one want is waiting, at Warehaus.
- **The free spot goes to past partners (25 September 2026).** The owner: "the fourth spot offered
  to past partners and to players who want that time". On 24 September ten of thirteen past matches
  never got past one or two players, and every match that filled was scored, so a match is lost at
  filling. The refill notice had reached nobody at all: it went only to a crew or a club's regulars,
  and only by push, which one player in 46 has. Now the people who played a finished match with
  somebody in the match in the last 60 days hear too, and a private match with no crew reaches them
  and nobody else. Each person hears once, on the channel they have: a private Telegram message
  whose ✅ is the card's own one-tap join, else an email with the match link, else a push. The
  window (90 minutes to 48 hours), the cap of 40, the level range and one notice per match stay as
  they were. At most ten of the 40 go by email (`REFILL_EMAIL_MAX`), because Resend's free tier sends
  a hundred a day. The hourly sweep now also finds a match that enters the window with a spot nobody ever
  took. `docs/DECIDING.md` rule 5 names the one private message. In production today the past
  partners a channel reaches are one to four per match.
- **A season table for each crew (25 September 2026).** The owner asked for "a small season table
  for each crew". Under the crew's matches, once it has two scored matches in the last 90 days: each
  member who played, by first name, with played, won and wins in a row, 🔥 from three, most wins
  first. It counts a match with a score and both pairs set. One bounded read,
  and a crew with fewer than two matches behind it never makes it. Production's one crew has one
  scored match, so nobody sees the table yet.
- **A group page shows names, not levels, and a crew can ask to join (9 October 2026, decision E,
  migration 0087).** The owner: "names visible, levels hidden, optional Ask to join", for social
  proof and privacy. On the group page's member list a visitor sees the members' first names and
  the count, and members see each other's levels; `GET /api/v1/groups/{code}` and the MCP tool
  `get_group` carry the names and the count, never a level. A match's own roster still shows the
  levels of its seated players, as every match page does. An admin switches on Ask to join in the
  group's settings (a ladies' crew, a level crew): a newcomer asks with an optional note, the admins
  hear it by Telegram, email or push, and see it on the group page, where they approve or decline;
  the person hears the answer, and a declined person may ask again after seven days. A seat in such
  a group's match is a seat, never a membership.
- **A channel the moment a player joins, and a calendar that keeps itself (25 September 2026).** The
  owner: "When a player joins a game, we need to capture a channel to contact them right away in a
  very smooth way and give something in return", WhatsApp, Telegram or email, and never push or SMS.
  Uptake of the old email-only calendar form was lukewarm, and the hurdle was "oh no, not another
  app". Where that form stood, a player with no channel now meets "Stay updated": changes, a free spot
  and the result card reach you there, and your calendar updates itself. Three choices, each
  something they already have: WhatsApp (only once a number is configured), Telegram, email. Telegram
  is one tap on the email's own signed `p_` link with the match's code on the end; the bot links the
  account and answers that /start with the match's card and a "📅 Add to calendar" button. WhatsApp
  opens with `LINK-<code>-<ticket>` typed; the ticket is the same kind, signed with Meta's app
  secret, and it links the number to the web player (folding in a row the number already had, one
  seat kept) and answers with the match and the calendar. Email is the invitation it always was.
  Once a channel is linked, the card is one quiet line ("Updates reach you on Telegram ✓") and it
  never asks again. A chat player's calendar is a feed of their own matches from thirty days back
  (`/p/<key>/calendar.ics`, a cancelled match marked, the same UID and fields as the invitation),
  offered as `webcal:` and through Google on a computer; the Android app cannot subscribe, and the
  card says so. The key is made from the personal token but is not it, so the address can sit in a
  chat or a calendar without being a way to sign in. An organiser's list of past players no longer
  shows a player's own number, only numbers the organiser typed. The settings on My matches carry the
  Telegram link and the email (`src/lib/domain/stayUpdated.ts`, `src/lib/calendarFeed.ts`). What
  WhatsApp then sends a linked player is the entry below.
- **WhatsApp carries the match (26 September 2026, migration 0082).** The owner's decision (option
  3.A): a player who links WhatsApp on the "Stay updated" card gets what the card promises there.
  Outside the 24-hour window WhatsApp delivers only a template Meta approved, so the four notices are
  four utility templates in English, Russian and Spanish (`data/whatsapp-templates.json`):
  `ks_match_update` (a change, with the match page's button), `ks_spot_open` (a free spot, whose
  "I'm in" comes back as the thread's own `wj:` join), `ks_score_ask` (the score, after the match)
  and `ks_match_result` (the result card's picture, once per player per match, ever, kept in the fact
  log as `whatsapp.result`). WhatsApp is the second channel after Telegram, and only for a notice
  that has a template (`tell()`'s `whatsapp` option, `channelFor`); a coach's notices stay off it. A
  send that fails for any reason (the day's cap, a template not approved yet, an error) goes on to
  email, then push, as before. `WHATSAPP_TEMPLATES_PER_DAY` (50 by default, 0 switches them off) is
  the cost guard, and one free spot pays for ten WhatsApp messages at most (`REFILL_WHATSAPP_MAX`).
  No button carries a personal link: a URL button's variable part must be a match code, or a code and
  `/card`. The number a player writes from is now indexed (`players_phone_idx`), because every inbound
  message looks it up. `scripts/whatsapp-templates.mjs` lists the templates Meta holds and creates the
  missing ones. The card's quiet line lists WhatsApp like the others ("Updates reach you on
  WhatsApp ✓"). Nothing reaches a person until the owner's account exists, the templates are
  approved and the WhatsApp variables are set (item 1 below).
- **No raw IP address in the rate limits (30 September 2026).** The owner's decision (option A). Every
  limit counted "per IP" (new identities, restore codes, feedback, the public API, the MCP endpoint,
  client error reports) wrote the caller's address into `metrics_daily`: about 200 rows a day, nearly
  all automated clients calling the MCP endpoint. The key is now a hash of the address keyed with
  `SESSION_SECRET` (`src/lib/ipKey.ts`), because a plain hash of an IPv4 address can be reversed by
  hashing all four billion of them. The same caller still lands on the same counter, so every limit
  works as before. The hourly job deletes rate-limit rows older than two days (`pruneRateRows`); a
  limit only ever reads today's row.
- **A match says how long it is (30 September 2026, migrations 0083 and 0084).** Erik wrote on 25
  September from his match page: "is the game 60min or 90min? I can't tell. The calendar invite sent
  out is 2h I think, but I think the booking app shows 90min". He was right: every event ended two
  hours after its start (`EVENT_DURATION_MS`), and nothing on the page said how long it was. The
  owner's decision of 30 September (option A): the organiser picks 60, 90 or 120 minutes, three taps
  under the time on the create and edit forms, 90 already chosen. `events.duration_minutes` holds it;
  existing matches became 90, and existing tournaments 120, the two hours they always had. The rule
  is `src/lib/domain/matchLength.ts` (`MATCH_LENGTHS`, `parseMatchLength`, which refuses anything
  else rather than rounding it, and `eventEnd`), and every reader of "is it over?" asks it: the match
  page, joining, the hourly sweep to past, the first score nudge (now when the match ends, rule 16),
  the past partners a free spot goes to, the current edition of a series and the club's court day.
  The match page says "until 11:00 · 90 min" beside the start; the Telegram, Discord and LINE cards,
  their notices, the WhatsApp line and the email say "09:30–11:00"; the link preview and the story
  picture carry "90 min"; the invitation, the Google link and the player's feed end at the start plus
  the length. A new length is a new end for everybody's calendar, so it bumps SEQUENCE and resends
  the invitation as a time change does. A tournament takes the same three lengths and starts at 120.
  "Play again", a group's weekly match and a series' next edition keep the length of the one before.
  The API takes `durationMinutes` on create and every match object carries it beside `endsAt`.
- **The tournament night at a glance (9 October 2026, no migration).** A competitor makes the format
  clear at a glance, and ours read "? Tournament" and "No rounds yet." Under a tournament's title the
  page now carries the night as chips: players in out of the field, the format, the score ("to 21
  points", "first to 4 games"), about how many rounds, the courts and the end. The help is named for
  the format ("How Americano works"), and before round 1 the one-line rule and a sample of the night
  ("10 players: about 2 courts, 4 per court, 2 rest each round, in turn.") are open. The create form
  says under Players what the night needs ("Needs 2 courts · 7 rounds for a full rotation · about 1h
  52m at 21 points") and warns, gently, when a full rotation runs past the booking. One pure function
  (`nightPlan` in `src/lib/domain/tournamentPlan.ts`) feeds all three, and the page computes the
  plan once (`nightField` picks the count) and hands it to the panel, so the chips and the sample
  give the same courts. Round 1 of an americano or a
  mexicano now starts with any four names or more, as the /americano generator always promised:
  whoever does not fit a court rests that round, in turn, and a rest adds no points. King of the
  Court keeps names in fours, because there the waiting players come in at the bottom court by the
  format's own rule. Rounds already drawn, and the next round of a tournament under way, are drawn
  exactly as before. The organiser's banner on a tournament names the round waiting for scores.
- **Find a game (9 October 2026, no migration).** The owner's decision C: a compact "Find a game"
  chip under the landing page's headline opens `/play`, the open games a visitor can join. It lists
  the listed matches and social tournaments of one city, soonest first, with chips kept in the URL:
  the city (the edge's city when it is one of ours, else Phuket), the day (Today, Tomorrow, This
  week, in the city's own zone), "Fits my level" for a viewer with a level, the club, and "Spots
  left only". Each game is one `EventRow` (`src/components/EventRow.tsx`): the time big and in
  tabular figures, the seats in the group rows' words, the level, the price, the format of a
  tournament, the club and the organiser's first name. It is one read (`findGames` in
  `src/lib/domain/findGame.ts`: one query with the seat counts inside it, at most 120 rows) and the
  rules are pure and tested in `tests/find-game.test.ts`. An empty city says so and offers the form.
  `/play` is in the More menu and the sitemap. Later, when a city has three or more open games, a
  strip of them above the form; and `EventRow` replaces the city page's, the venue board's and the
  group page's own rows.
- **"Who is here?" and a night that updates itself (9 October 2026, no migration).** Before round 1
  the organiser (or whoever holds the manage link) sees every name with a tick, ticked by default,
  and the waiting list unticked. "Add a walk-in" seats a name the way "Open spot" does. On a full
  night it adds that one spot: the waiting list moves back a place and nobody on it is moved up. "Generate round 1" is now "Start with N
  players" and draws only the ticked names; King of the Court says how many to tick, add or untick
  to reach a four. The unticked leave in the same write as the draw (the feed records each one,
  as "Remove player" does) and hear "We started without you" by the removal's own email, with no
  spot offered to strangers and no waiting list moved up at the moment the spots close. While the
  night runs (round 1 drawn, scores not final, the booking not over) the page asks the server
  again every twenty seconds while it is on screen, so a score typed on one phone appears on the
  others; a score box keeps what its own phone is typing. An organiser who unticks their own name
  gets no "We started without you". The club's TV view (`/t/[slug]/tv`) was skipped: it reads the
  serious tournament's competitions only (`liveBoard`), never a social night's rounds, so the match
  page's live refresh is the night's screen. `src/lib/domain/checkIn.ts`, proven in
  `tests/check-in.test.ts`.
- **Bigger text, and a dark theme that follows the phone (9 October 2026, no migration).** "Bigger
  text" is one switch on My matches and in the header's ⋯ menu, for anybody, account or not. It is a
  cookie (`km_text`, `src/lib/textSize.ts`) that the root layout reads, so the first paint is already
  the chosen size: the root goes from 16px to 18px and the chips to 13.5px. Every size is in rem, so
  the whole app grows with it. The dark theme needs no switch: `src/app/globals.css` gives the same
  colour names a dark set under `prefers-color-scheme: dark`, an ink-navy ground with the same lime.
  `tests/contrast.test.ts` holds every text colour at 4.5:1 in both themes, and fails on a new
  `bg-white` or `text-white` outside the few places white is meant (a QR code, the brand buttons).
  The club's TV page, the printed poster and the embeds stay light (`data-keep-light`), with a light
  theme-color for the browser's bar (`KEEP_LIGHT_VIEWPORT`). A switch that is off has its own knob
  colour (`knob-off`), light in the dark theme, at 3:1 or better on its track. With Bigger text on a phone the
  header shows the mark without the word, and the e-mail field never gets narrower than its placeholder.
- **Who a match is for (9 October 2026, migrations 0085 and 0086).** The owner's decision G1: a match
  can say "Men", "Women" or "Mixed", and "35+", "45+" or "55+". The tag is on the event, never on the
  player: no gender and no age is stored about a person, and nothing is checked at join. It sits behind
  the level chip on the create and edit forms ("Who is it for?"), so the form is not one line longer
  for anybody who skips it, and shows as one chip beside the level wherever the level shows: the match page, the
  club's board and day, the city pages, the group rows, the series page, the embeds and the Telegram,
  Discord and LINE cards ("🎚 Level 3.0–4.5 · Women · 45+"). `events.category` and `age_min`, with the
  same pair on `series` and `club_slots`, so a ladies' night keeps its tag on every edition and a
  club's weekly "Ladies social" on every match it makes; "Play again" and a group's weekly match keep
  the tag of the one before. The rule is `src/lib/domain/eventTags.ts`. The API and the MCP take
  `category` and `ageMin` on create (anything else is refused with a 422) and every match object and
  board row carries them. Filters on a listing come later.
- **A crew's own Telegram group (9 October 2026, migrations 0089 and 0090).** The owner's decision:
  a crew can run its own Telegram group with the bot as an admin, opted in group by group (DECIDING
  rule 31). A crew's admin finds "Run a Telegram group for this crew" on its page. A line above the
  link asks for a new group only for this crew's padel. One link picks the group and adds the bot as
  an admin with two rights (pin, invite links).
  The bot ties the group to the crew, pins its notice ("It reads messages in this group … It never
  keeps the text"), and makes the invite link the crew page then shows its members ("Join the crew's
  Telegram group"). From then on "in", "+1", "я в деле", "me apunto" take the seat of the one open
  match, "out", "can't make it", "не смогу", "no puedo" give it back, and "who's in Thursday 7pm
  Rawai?" makes the match at a court the chat already knows and posts its card as the reply (a new
  court goes through /new); the card is edited and the bot answers
  with a reaction, never a message. With two matches open it asks that person alone. In any group, a
  reply "+1" to a card now takes the seat as the ✅ button does. The `/new` line reads Spanish
  ("mañana 19:00 Rawai", "el jueves a las 20", "a las 7 de la tarde") as the Spanish welcome always
  said it did, and a place the chat already knows wins over leftover words: its usual court or the
  sender's, by name or by its area, and a listed club in its zone by the club's own words, never by
  a city or an area alone. /quiet from a group admin stops it acting on words. No message text is
  stored anywhere.
  Changed on 11 October 2026, after an audit. The first group tied stays the crew's group. The bot
  refuses a second group of the same crew, and another crew's link, until /quiet there. A session
  wrote this limit on 11 October 2026; the owner has not decided it. A first group that the bot is no longer in frees the
  crew. The bot asks Telegram about that group once, when somebody taps the crew link in a new group.
  The bot stops reading when it loses the right to pin. The invite link follows the right to invite,
  and it goes at /quiet. The pinned example asks at the crew's own court. The bot also reads the
  question asked after the match ("Let's play Thursday 7pm at Warehaus, who's in?"). A question with
  "no" and no court in it makes no match. A seat taken by a word or a tap sends that person alone the
  calendar feed's button, once. A session added this on 11 October 2026 (option A of the audit);
  the owner has not decided it. The card carries "Book this court". A /new line names a listed club only in full. A
  city, an island, a district or an everyday word such as "Asia" never names a club. The owner, 10
  October 2026: "Yes, but only on the club's own words". Outside a crew's group, such a /new match
  goes on the club's board when it sits at the club. There the club's regulars hear about a free
  spot, and the bot's answer has one tap to take it off. A session built this default on 11 October
  2026 (option A of the audit); the owner has not confirmed it. In a crew's group, only the word "public" puts a /new
  match on a board.
- **Fixed pairs (10 October 2026, decision F, migrations 0091 and 0092).** The owner: "Fixed pairs in
  social tournaments (two partners play every round together), as Phuket nights often do." The create
  form's format step has "Fixed pairs", off by default, for americano, mexicano and King of the Court,
  and the organiser can switch it in the panel until round 1. Pairs sign up together: the join takes a
  partner's name, which becomes a reserved spot with its own link that the partner opens to claim it
  (rule 24). A player alone is listed as "Ana · Partner needed", and anybody taps "Be their partner".
  One partner leaves and the other needs a partner again; a partner who is still only the name the
  leaver gave goes with them, and nobody takes a player out. The waiting list moves up by pairs, a
  single past a pair that does not fit yet, with the promotion notices that already exist. The organiser pairs two singles and splits a pair before round 1, a walk-in may bring
  a partner, and "Who is here?" ticks a pair at a time. The pair is the unit of the draw: americano
  rotates the opponents (the circle method, so every pair meets every other pair once in P − 1 rounds,
  or P with an odd field; on fewer courts each round is planned ahead, so four pairs on one court meet
  each other once in six rounds), mexicano puts the pairs on courts by the pairs' table and King of the
  Court moves pairs up and down; round 1 takes two complete pairs or more, nobody's pair rests twice
  before every pair has rested once, and the pairs lock at round 1. The table, the ranking and the
  podium rank pairs; the night's chips carry a Fixed pairs chip and count rounds and courts by pairs;
  the Telegram, Discord and LINE cards list one pair a line; and a finalised night moves each partner's
  level once by the pair's place. `events.fixed_pairs` and `slots.pair_id`, the key two seats of
  a pair share. The rules are `src/lib/domain/fixedPairs.ts` (the draw, pure) and `pairSeats.ts` (the
  seats), proven over whole nights of 2 to 8 pairs in `tests/fixed-pairs.test.ts`, on the database in
  `tests/fixed-pairs-night.test.ts`, and as six players on a phone in `e2e/pairs.mjs`. The API and the
  MCP take `fixedPairs` on create and `partner` on join, and every match object carries `pairs`.
  Later: the /americano generator with fixed pairs, and a series or a club slot that keeps them.
- **A switch for each notice kind, quiet hours, and an inbox (10 October 2026, migrations 0093 and
  0094).** The owner's decision D. "Notices" on My matches is one line that says what is set ("6 of 7
  on · quiet 22:00–08:00") and opens to seven switches with one line each (match changes, reminders,
  open spots, club matches, scores and results, the crew, lessons) and quiet hours from and to. Every
  notice to a player goes through one gate (`src/lib/domain/notices.ts`, the rules in
  `noticeKinds.ts`): its row lands in the inbox first, one insert for a whole fan-out, and it is
  delivered only when the kind is on and it is not the player's quiet hours, unless the match starts
  within three hours. A switched-off kind stays in the inbox and is never sent; what quiet hours held
  goes as one short message per channel when they end, from the hourly job. The inbox on My matches
  shows the latest twenty, newest first, in the reader's own language (the rows keep a message key
  and plain facts, never words and never a link), reads itself when opened, reads a match's notices
  when the person opens that match's page (since 15 October 2026), and counts the unread on
  the header as a bell with a number, a link of its own named "2 new updates" (since 12 October 2026:
  a bare "2" on My matches read as a count of matches), which opens the inbox, also when the tap is on
  My matches itself; while it has new notices the inbox sits first on My matches. The bell sits on the
  corner of My matches, or of the ⋯ menu when a role's door stands outside, so it takes no width on a
  phone and is never read as a count for that door. Club matches are off by default (decision B), for push as well as email.
  Every existing player keeps every other notice; the old activity-email switch keeps its meaning as
  a switch on the email channel. Ninety days, then the hourly job prunes. Proven in
  `tests/notice-kinds.test.ts` and `tests/notices.test.ts`.
- **Free court times read from the booking platforms, every 15 minutes (10 October 2026, no
  migration).** The owner's decision (DECIDING rule 35): "scraping at risk of being blocked is
  acceptable, just do it." Built: `src/lib/booking/scrape.ts` is the frame, and three readers
  (`src/lib/booking/adapters/`) read the free courts: Playtomic and MATCHi from their public club
  pages, and Book & Go, the system behind the club apps of Prime Padel, MBP Sports and Sterling, from
  the public feed those clubs' own web apps load. The Padel Society shows free courts only inside its
  app, so it has no reader. Each platform picks its own clubs, at most eight a run, by the booking
  link or, with none, a website on the platform (most directory clubs).
  Today is read every 15 minutes for every club a reader can read, and the next two days about
  hourly. (Until 11 October 2026 only a club people used was read every 15 minutes, and production had
  none on a platform, so every club was read hourly.) Each platform has its own lane at one request a
  second, the run stops before 45 seconds, and the cache keeps three days of free courts in
  `clubs.availability` (`source: "scrape:<platform>"`) as pieces that never overlap. A feed the club
  shared always wins. It rides the five-minute push job on every tick, each tick reading about a third
  of the clubs, so it costs no invocation and no migration. A 401, 403
  or 429, or a challenge, stops the platform: it rests six hours, then a day, then a week. A page
  that changed at two clubs stops its reader until a deploy of new code. A `scrape_off_<platform>`
  row switches a platform off with no deploy, and `SCRAPE_DISABLED` does it at the next redeploy. The
  service board has a line for each platform: fresh, resting until, stopped, or off, and the listed
  clubs the job never reads; a platform with no reader has a "no reader" line. It never signs
  in, never books and never pays; the player books and pays on the platform. The club page, the
  lists and the API show today and name the platform; the best times read the three days (the
  entry on the best times below).
- **The two WhatsApp pains (10 October 2026, no migration).** The owner: "you have to leave the chat
  group; you have to basically log in each and every time you click a link from within the whatsapp
  group." A link in a group opens the phone's default browser, and each browser keeps its own cookies,
  so a player in a browser that did not know them typed their name and became a new record; the
  email code and Telegram, the ways back, reached 2 of 21 players. No link can keep a player inside a
  group. What shipped:
  - **"That's me" signs in** (the owner's decision, DECIDING rule 34). On the match page a browser
    that knows nobody sees "That's me" beside each record of this line-up the rule allows, and on the
    open spot when the name typed is one of them; two taps sign in as that record (the first asks
    "Sign in as Ana?" and sends nothing, and a tap anywhere else takes the question back). A browser
    that already made its own new record folds it into the old one (`mergePlayers`, never `proved`) when
    that record is in the match or crew too, so a crew member not on this line-up joins first and is
    then offered the fold; the old record keeps the better place, and a freed seat goes to the first
    player waiting. Never the organiser or a crew admin, never a record with an address, a phone, a
    chat account, a push device, a coach's book, a claimed club or a public profile, never one that
    organises any match, crew, series or competition, never a coach's student, never a member of a
    group that asks to join, never a record with no part in this match or crew, never one of two of
    the same name ("José" typed two ways is one name). Twenty taps a day per address, three sign-ins
    a day per record. The session it starts shows no personal link until the record proves something.
    `src/lib/domain/thatsMe.ts`, proven in `tests/thats-me.test.ts`.
  - **Counters that find the jar.** Every WhatsApp button that carries a match link tags it `?s=wa`;
    each record made from a name counts its browser class (`newid_ua_*`), its source and whether its
    name was already in the match; each way a browser signs in counts itself (`signin_*`).
    docs/OPERATING.md names them all.
  - **Tell the group.** Once in, a ghost button beside Leave opens WhatsApp's share with the line-up
    ("🎾 Sat 18:00 · Rawai · 3/4: Ana, Bo, Cy · 1 spot") and the match link; never a personal link.
    The link preview under a pasted match link says the same: the names of the players who are in,
    as the page shows them, how many spots are held (no names), the open spots, day and time.
    `src/lib/domain/groupLine.ts`.
  - **Paste the names from the group.** On the organiser's panel: the replies copied from the group
    ("1. Ana 2. Bo", "+1 Cy", one name per line, copied messages, emoji, three languages) become one
    reserved spot per name in one request (`reserveManyAction`), names already in skipped, the names shown before
    anything is held. `src/lib/domain/pasteNames.ts`.
  - **The iPhone's home-screen card** says that links from WhatsApp open in the player's browser, not in
    the icon. Until 12 October 2026 it said "Safari"; the phone's default browser can be Chrome, and no
    Apple source says where a WhatsApp link opens.
  - **The WhatsApp bot, still off:** JOIN (`JOIN-7KQ2` or `JOIN 7KQ2`) takes the seat at once and
    answers with the line-up and three buttons (can't make it, who is in, add to calendar); a pasted
    match link shows the match; a ranged match asks the level with three buttons, not a link; the
    help says what the bot does. The match page offers the hand-off only where a reply can come back
    (`whatsappLinkable`). Two open faults (a second record on the first JOIN, and template buttons
    that open WhatsApp's own browser) are under "Next, in order", item 1.
  - **What was untrue, corrected:** WhatsApp's own browser does not open group links; a number is
    not proof to `foldSameNameRows`; replies inside the window are service messages, and Meta charges
    them past the first 1,000 a month for each business number (US$0.0113 each for a Thai number;
    Meta's pricing page, checked 12 October 2026). Until 12 October 2026 this line said every reply
    was charged from 1 October 2026.
- **The best times, and a court a player books (10 October 2026, migrations 0095, 0096 and 0097).** The
  owner's choice, "Best times + one-tap booking by a player" (DECIDING rule 36). The free courts clubs
  share, or that a platform shows publicly (DECIDING rule 35), are cached on the club's row;
  `src/lib/domain/bestTimes.ts` ranks them: a usual club at a usual time first, then the soonest, one
  time per club and day, at least two hours out, up to the end of the sixth day, inside every free
  stretch. A club's own feed wins over a platform's read, and a platform's read is shown for two hours as on
  the club page. Its times were named as the platform's ("on Playtomic") until 11 October 2026, when the
  owner hid the name in the chat and the chips (the entry on the three court-time decisions below). They show where people
  pick a time: on the create form the club's free times lead the row of time chips, the person's usual
  times after them (a tap fills the day, the hour and the club's zone), and a line under the time says
  whether the club shows a court free then, in the club's hour when the zones differ;
  on /play, below the games while a city has fewer than three open games, "Free courts", each row one
  link to the form; and in a crew's Telegram group or a private chat only when somebody asks ("times?"
  with its question mark in a group, "when can we play?", /times), as one reply a minute at most
  whose buttons make the match and post its card. Each read is bounded: the create form reads the
  feeds of the twelve clubs a person is likely to pick, /play thirty of the city's own clubs first, and
  every read cuts the cache to seven days in the database. On the match page the organiser and the players get,
  until the match starts, "Book this court" (Playtomic and MATCHi open on the match's day; every other platform on the club's
  page), with the court, day, time and length beside it, and "I booked it", which the page, the cards,
  the share text and the API then show as "Court booked ✓ (by Ana)" (`events.court_booked_at`,
  `court_booked_by`; any player takes it back, and a new hour clears it). The club directory gained
  booking links and platforms (Book & Go, PodPlay and The Padel Society are recognised now), which
  migration 0097 writes to the directory's own rows. Nothing books or pays: a player does, in the
  club's own app.
- **Paste your booking (11 October 2026).** The owner booked a court at Warehaus in The Padel Society's
  app and asked: "how do I turn this into a match and match card/link by just copy and pasting the
  link?" A person pastes the booking's link or its share text on the first page or to the bot. Kicksmash
  fills what the paste gives: the club, the day, the time, the length, the court, the price and the
  players, where the words, a screenshot or the link's preview carry them. A price is the cost per player
  only when the paste says so; any other price is the court's total, which the form names in one line
  (since 15 October 2026). The owner's own Padel Society
  link alone gives none of them (see the end of this entry).
  `src/lib/domain/bookingPaste.ts` is the reader. `src/lib/booking/unfurl.ts` reads a pasted link once,
  as a chat app's preview robot reads it (DECIDING rule 35). It skips a platform that rests after a
  block or that a switch holds. On the first page, "Booked already? Paste it" opens the form filled. The
  form marks what the booking left out and what to check, and keeps the match off the venue board. The
  create button holds the players and marks the court booked by the organiser ("Court booked by me").
  In a private chat, the bot says what it read. "Create match" makes the match when the person's own
  words gave the club, the day and the time. The answer then becomes the match's link, ready for the
  WhatsApp group where the fourth player is wanted. "Edit first" opens the same filled form. The Padel
  Society keeps a match's club, day and players in its app's private API, which Kicksmash never calls.
  A session wrote that limit into DECIDING rule 35 on 11 October 2026; the owner has not decided it.
  Its preview gives the match id only, so the words that the person pastes carry the rest. Since the
  audit of 11 October 2026: the WhatsApp thread answers a pasted booking with what it read and the
  filled form (`src/lib/whatsapp/paste.ts`); it does nothing until the owner's WhatsApp number is set.
  The paste box names book@ ("Or forward the confirmation to book@kicksma.sh"). No door puts UTC in the
  form's link any more: the zone is the club's, else the browser's or the chat's, else the form takes
  the person's own. A day or a time the booking did not give keeps the form's own and is marked as not
  the booking's. The bot shows "Create match" only when the paste gives a club, a day and a time. Such a
  paste always shows a booking (`showsBooking`), so the mark "court booked" is true.
- **The one working group repeats itself (11 October 2026, no migration).** The owner's decision,
  option A, "Make the one working group repeat itself", and "Yes, one message each" (DECIDING rule
  37). Production had one group of four or five in Phuket, every full match made by hand with the same
  people. The last one made before this change was EfUa (made on 4 October, played on 9 October). The
  next, TDsv for 17 October, was made by hand on 11 October, about two hours before this change shipped.
  "Play again" on the score panel now asks for the day and the
  time in one control above the button, a week on by default; everything else carries over and a
  crew's match stays the crew's. Each player who sat in the last match gets one "Ana made the next
  game: Sat, Oct 17 18:00 at Warehaus. Are you in?" (`notifyPlayAgain`, sender `playAgain`, kind `crew`):
  one insert for the whole round, the switch and quiet hours respected, the inbox keeps it, the card's
  own one-tap join in Telegram and the public match link everywhere else, and one round per old match
  (the old match's row is locked, the fact `match.play_again` is the record), and only once the match
  was played (started, not called off, scored), and only by its organiser or a player seated from
  before the start, so a stranger who takes a seat in a coming match, or a free seat after the start,
  cannot send it; once a match has started, only its organiser moves its start, so a latecomer cannot
  move it past their own seat. A second tap at the same day and time lands on the game already
  announced, and two taps at once, or a tap beside the hourly job, make one game at a crew's hour. The email
  carries no "get this on Telegram" line, because its ticket binds whoever taps it. "Same time next week?"
  moved from the card page to the score panel under it, renamed "Make it weekly" and made the quieter
  button. The two taps never make two games at one hour, in either order: "Play again" at an hour the
  weekly slot already filled lands on the crew's game and the round announces it, and the slot skips
  an hour "Play again" already filled and tells only the crew members who have not heard of the game.
  Nobody hears about one game twice (`toldOfGame`). A player who already sat in a finished, scored
  match with the organiser, from before its start (a score typed in at the court counts, and so does a
  scored americano), skips that organiser's level range on every door (`admissionAt` in
  `src/lib/domain/playAgain.ts`; rule 21); a confirmed-levels-only match still takes a confirmed level.
  A session added this waiver without a decision; the owner chose to keep it on 11 October 2026.
  No WhatsApp template carries the message yet. After the audit of 11 October 2026: the score panel
  names the next game when it exists already (the game the round announced, or the organiser's own
  game at the same club in the next 14 days, made by hand or not, in the last match's crew or with no
  crew), the control defaults to its day and time, and a tap there lands on it (`nextGameOf`,
  `organiserGameAt`). Outside Telegram the message has one line under the question, and the line
  names no button. The email has an "I'm in" button, and a tap on the push opens the same link: the
  match page at the join step (`?join=1`). A night played again keeps its named courts, and a read
  that fails after the claim takes the claim back, so the round is never spent on nobody.
- **The held place by name (11 October 2026, no migration).** The owner asked: "danny clicks on the
  generic one kicksmash doesn't know its danny and would it let confirm danny's place?" The decision
  was "Yes, two taps" (DECIDING rule 34). An organiser holds a place for a name with no record, for
  example with "Paste the names". A person who types that name on the plain match link gets "Take
  Danny's held place". The first tap asks, and the second tap confirms the place with the personal
  link's own write, so the organiser hears "Danny confirmed". Since 6 November 2026 the row itself
  shows "I'm Danny", and one tap takes the place; the typed name stays as the second way, with its two
  taps. The place has no email and no phone, and no other record of the name sits in the match
  (`src/lib/domain/heldByName.ts`). The personal link
  changed the same day: a viewer who is in the match already gets no "I'm in" on another person's
  place. After the audit of 11 October 2026, the offer also shows on a full match with a waiting list,
  in the name field of the waiting list, and to a browser that knows a record of the name, in place of
  its one-tap Join. A full match with a closed waiting list shows no join; since 6 November 2026 the
  row's "I'm Danny" and the personal link fill the place there, and the line under the line-up says
  "Tap your name above" in place of "Ask the organizer". The Go key sends no join while the offer is
  on the screen. The web's join (`joinAction`) refuses a join that puts a second record of the name
  beside the place. Under the offer, a different person of the same name reads how to get in: a last
  name on My matches.
  Since 12 October 2026 every other door keeps the place too, through the rule every door asks
  (`joinWithPolicy`, `tests/held-name-doors.test.ts`). `join_match` in the API and MCP refuses, as
  the web does, and writes nothing. A chat takes the place for the account's own record: the Telegram
  ✅ and "+1", the Discord and LINE buttons and the WhatsApp JOIN. A chat's link to the match page
  opens a browser that does not know the player, where a take would make a second record. The answer
  says whose place it was: "Not Danny? Tap ❌ and tell the organizer." A session chose this after a
  review; the owner has not decided it (DECIDING rule 34).
- **The held place keeps a past player's record (11 October 2026, no migration).** The owner asked
  whether a held place may keep the record of a player who played with the organiser before, after
  Danny got a second record; the answer was "Yes, keep the record" (DECIDING rule 34). The open spot
  offers "Played with you", and a held name with one past player of that name offers "Keep Danny's
  matches" (`src/lib/domain/heldRecord.ts`). The personal link signs a browser that knows nobody in as
  that record, by name, inside the "That's me" limits; a record with an email or Telegram proves
  itself first, a record with another limit is sent to the organiser, and any other record is refused. A join by the record takes its own place, and a plain join of its name from a browser that knows nobody is refused. A place with a phone keeps no record. A session by name gets no manage link. The same
  day: "That's me" signs in a record that organised only past matches, and "Are these yours?" moves
  no crew's admin role by name, shared match or not. Danny's two production records became one on 12
  October 2026: the newer record was merged into the older one, and production holds one Danny (checked
  through `/api/admin/sql` on 12 October 2026).
- **The past player's question, before and after the match is made (12 October 2026, no migration).**
  The owner asked: "As organizer before and after creating the match should be able to select from
  players they played with before, and if manually typed and it matches a previously played person it
  should ask if its this person to avoid creating dupes." The create form shows "Played with you"
  under the names, as the open spot does. A typed name that a past player carries asks "Is this Danny,
  who played with you on Sep 13 at Kross Padel?" before its place is held, on the three web doors: the
  create form, the open spot on the match page and "Paste the names". Two past players of one name ask
  "Which Danny is it?". Each answer stays on the screen with "Change" until the place is held. Only a
  Yes and a chip go to the server, as the name, the day and the club the question showed, and the
  server finds the record again (`recordForAnswer`; `src/lib/domain/pastAsk.ts`): no id reaches the
  browser. "No, someone new" holds the place by name. The Telegram bot's match from a pasted booking
  holds its names with no question yet; book@ and WhatsApp hold no names.
- **The count line and the court's undo (12 October 2026, no migration).** The line beside "3/4
  players" names the held places: "1 place held for Alberto", or "1 spot left · 1 place held for
  Jordi", and past three it counts them (`countParts` in `src/lib/domain/groupLine.ts`). The owner's
  TDsv read "FULL", "3/4 players" and "No spots left" together. Beside "Court booked ✓ (by Erik)" the
  way back is "Undo", named "Undo: mark the court as not booked" ("Снять отметку" in Russian), where
  a button that said "Not booked" read as a second status.
- **Two more doors for a booked court (11 October 2026, no migration).** The owner's decisions of
  11 October 2026 (DECIDING rule 36). A person forwards a booking confirmation to book@kicksma.sh, or
  writes the booking in a mail. One answer comes back from book@ with the club, the day, the time and
  the length that Kicksmash read, and the link to the filled match form. The court, the price and the
  players go only in the link, so a faked sender cannot make book@ repeat a stranger's words. Nothing
  else happens: no match, no held name, no sign-in link, no link of the mail opened, and nothing of the
  mail is kept. A robot, a bounce, a list, our own domain, a reply that quotes the answer and a mail
  with no booking get no answer. One address gets three answers and thirty reads a day, and book@
  sends thirty answers a day in total (`src/lib/booking/bookMail.ts`). A pasted invitation that a platform makes for strangers (a Padel
  Society invite, a Playtomic match, a MATCHi share) now goes onto the match. The match page shows
  "Join this booking on The Padel Society", so the fourth player can join the booking in the
  platform's app too. The query string goes, and a PodPlay invite or an email's link never shows
  (`madeToShare` in `src/lib/booking/platforms.ts`). The create form shows the whole link, and the
  organiser can take it off with "Don't show this link". The bot's "Create match" carries it too. "Play
  again" does not copy it to the next game.
- **A booking screenshot fills the match form (11 October 2026, no migration).** The owner's decision
  of 11 October 2026 (DECIDING rule 9). The paste box on the first page has "Add screenshot". The
  browser makes the picture smaller and sends it. The AI model reads it once, and the match form opens
  with what it read. The typed words win over the picture. Kicksmash keeps neither the picture nor the
  reply. One address gets five reads a day, and all people together get twenty. No read goes past the
  owner's monthly cost cap, or while Anthropic refuses the key. Then the box says so in one line, and
  the text still works (`src/lib/booking/screenshot.ts`). The privacy page names the screenshot under
  Anthropic.
- **Three court-time decisions (11 October 2026, no migration).** The owner answered "Which court-time
  changes do you want? Choose any." with three answers (DECIDING rules 5 and 36).
  - **Playtomic's checkout, filled in.** On the match page, "Book and pay on Playtomic" opens
    Playtomic's own checkout with the court, the start and the length filled in, when a read at most 90
    minutes old listed exactly that start and length; else the club's day page, as before. The reader
    keeps the exact starts Playtomic lists (about 1 KB a club, in the cache, read only by the match
    page), and each read of a club page checks that its script still builds the link. While it does
    not, the reader keeps no starts, so the match pages give the day page from the next read of each
    club, within 90 minutes at most, and a counter and the service board say so. The link holds only a
    court the read named, so the page always names the court beside the button. The player's browser
    opens the link; our server never does (`src/lib/booking/prepare.ts`, `offers.ts`).
  - **The weekly best times.** 24 hours before a crew's weekly slot, the bot posts up to three courts
    free near the slot in the crew's own Telegram group, once, silently, unasked. A button makes the
    match, or joins the crew's game when it is on already; a time that overlaps a game of the crew gets
    no button, so a tap never gives the crew two games at once. Nothing when no court is free or the
    court is booked; /quiet stops it (`src/lib/telegram/weeklyTimes.ts`).
  - **No platform's name in the chat or the chips.** The "times?" answer, the weekly post, the time
    chips, the line under the time and /play name no platform. The booking step and the club page's
    source line still do (`src/lib/domain/bestTimes.ts` carries no name).
- **Face ID or a fingerprint, from any browser on the phone (12 October 2026, migration 0099).** The
  owner's decision, DECIDING rule 39: "Passkeys", "Only a proved browser", "Own record only". A link in
  a WhatsApp group opens the phone's default browser, which may not be the one that knows the player,
  and six of the eight active players have an email, so "That's me" never helped them. After a join, a
  quiet card offers "Remember me on this phone"; the phone's password manager keeps a passkey, and
  every browser on the phone can use it. "Played before?" now stands open under the name field of the
  match page's join form, with "Sign in with Face ID or fingerprint" first and the email code after it,
  and a closed line under the line-up, "Played before? Sign in", opens that form and its help, so a
  player seated from another browser needs no Join. A sign-in signs in the passkey's own record and
  folds the new record that browser made into it, only when nothing proves or reaches that record and
  the names agree; a session by name never saves one.
  My matches shows the same quiet card, with its own "Not now", until the record has a passkey, then
  lists "Phones that remember you" with Remove and a small "Also remember this phone". Kicksmash keeps a
  public key, a label and two dates, never a face, a fingerprint or a password (`/privacy`), and the
  download of a player's data lists each phone by its label and dates. `src/lib/domain/passkeys.ts`,
  `src/lib/passkeys/webauthn.ts`, `src/actions/passkeys.ts`; proven with real signatures in
  `tests/passkey-ceremony.test.ts` and with Chromium's virtual authenticator in `e2e/passkeys.mjs`.
- **The AI key may name its workspace (15 October 2026).** `ANTHROPIC_WORKSPACE_ID` goes with every Messages API call as `anthropic-workspace-id`, and an answer that says the key has no workspace counts as a refused key, so its listening items stay new or come back (`anthropicHeaders`, `keyRefused`, `restoreRefusedItems` in `src/lib/ops/anthropic.ts`; `tests/anthropic-workspace.test.ts`).
- **pg_cron's run log stops growing (15 October 2026, migration 0101).** The owner's decision: "Yes,
  weekly cleanup (Recommended)". pg_cron kept one row for each run of each job, 456 a day, and nothing
  deleted them: 18,071 rows and 7.27 MB, the largest relation in the database. The job
  `kicksmash-cron-log-cleanup` now deletes the rows that ended more than 14 days ago, each Sunday at
  03:17 UTC (docs/OPERATING.md, "Cron jobs").
- **The match page on a phone, and the organiser's screens (15 October 2026, no migration).** All 11
  joins in production came through the web match page. The fixed "Join this match" now sends the open
  name form when a name is in it, through the form's own checks (the name, the held place, the level);
  before, a second tap did nothing. The venue line takes two lines before it cuts, so the court shows
  ("WAREHAUS.club · Co…" at 390 px). A match under way says "Started 1 hour ago". "Leave waitlist" asks
  "Leave the waiting list?". The score form starts empty, with 6 and 4 as placeholders, and "Save score"
  waits for typed numbers (`typedSets` in `src/lib/domain/scores.ts`), because an untouched 6-4 could be
  saved as a real result. "Book this court" goes at the start, and the club is not read for it then;
  "I booked it", the booked line and "Undo" stay until the end. After a join, "Your level?" waits while
  "Stay updated" still asks for a channel. For the organiser: a pasted price fills "Cost per player"
  only when it says it is per player ("/person", "pp", "each", or "Price per person:" before it); a
  bare price is the court's total, one
  line under the form and in the bot's and the thread's answer, and never the match's cost (it once read
  "1,600 THB per player"). Opening a match page marks the viewer's notices about that match as read
  (`markMatchNoticesRead`, one indexed update after the response), so the bell counts only what is
  unseen. The share page names the day, the time, the club and the court under "Your match is live".
- **The owner's decisions of 15 October: whom Kicksmash cannot reach, and "Sign in as Danny?" (no
  migration).** 13 of 16 past matches never filled, and the free-seat offer reaches only a past partner
  with a channel (7 records of 21). The organiser's panel now says "Kicksmash can't reach Tim and
  Adrian. Send them the link." with the match's WhatsApp share: the offer's own past partners (a match
  that ended in the last 60 days) whom it cannot reach, first names only, only for the organiser, only while a place is open and
  before the start (DECIDING rule 7, `src/lib/domain/unreached.ts`). A browser that knows nobody and
  types the name of a player seated or waiting in the match no longer makes a second one: Join asks
  "Danny is in this match. Sign in as Danny?" with "That's me", or for a record with an email or a
  passkey its own doors, and "I'm a different Danny" joins as typed; `join_match` with a name and no
  token answers 409 `name_seated` (DECIDING rule 34).
- **"Stay updated" stays on the screen after a join, says only what went, and counts its asks (15
  October 2026, no migration).** It is the one ask that makes a new player reachable. On Chromium
  (Android) the page's scroll anchoring moved the page 310 px at the join, and the card ended above the
  screen. The match page now turns anchoring off, as the share page does, except on a live night. From
  the third seat on, and on the waiting list, the card still went into the hero above the screen, on
  every phone. Now a card that appears above the screen at a join scrolls into view, and a reload never
  moves the page. The card, the invitation page's form and the email row say only what went: "Calendar
  invite sent" for a seat, "Your link is in your email" on the waiting list (the invitation follows a
  place), and no mail line for a session by name. "Send it again" refuses a session by name, because
  every invitation carries the personal link (DECIDING rule 34 already said so; this door did not ask).
  Two other doors still mail the link to an address that such a session typed ("Open, small", item 7).
  `stay_asked` and `stay_linked_email` (a save on the card itself) count the card beside
  `stay_linked_telegram` and `stay_linked_whatsapp` (docs/OPERATING.md).
- **The right day and the right time (15 October 2026, no migration).** The match page counts calendar
  days in the match's own zone: TDsv, on Saturday at 11:00 in Phuket, read "Starts tomorrow" from
  Thursday 11:00 to midnight, and now reads "Starts in 2 days" (`relativeTime` with `tz` in
  `src/lib/dates.ts`). Under one day it still counts hours. The create form opens on the organiser's
  usual time from the matches that people played, with two or more taken seats
  (`getPlayerTimePatterns`, one read of those matches' seats); before, Erik's form opened on Fri 18:00
  from three try-outs that nobody joined. An organiser with no such match keeps the chips of the whole
  history. The keyboard's Go key on the name, the venue or the court moves to the next field and never
  creates a match (`enterMovesOn` in `CreateEventForm.tsx`): 14 of the 27 matches of the 60 days before
  started exactly at the default time. Go with the venue list open picks the first suggestion, but the
  club that the field already holds is no pick (`venueGo` in `VenueCombobox.tsx`): a returning
  organiser's own club is filled in, and one Go there moves on to the court.
  Two other doors still mailed the link to an address that such a session typed; the owner's decision of
  16 October 2026 closed them (below). `stay_asked` and `stay_linked_email` (a save on the card itself)
  count the card beside `stay_linked_telegram` and `stay_linked_whatsapp` (docs/OPERATING.md).
- **The owner's four decisions of 16 October 2026 (no migration).** An address that a session by name
  types is kept only once the 6-digit code it was sent comes back, and the session is then a full one,
  so no personal link reaches an address nobody proved (D3, DECIDING rule 34; "Open, small", item 7).
  "Danny is in this match. Sign in as Danny?" shows only Danny's own doors: the email code if he has an
  address, Telegram if he linked it, Face ID if he saved a passkey, and none for a record with no proof
  (D4). A player whose join request waits gets the "Stay updated" card, and the organiser's answer and
  the move up from the waiting list reach a player with no working address on Telegram, WhatsApp or
  push, once (D5, DECIDING rule 33). On the plain link, a name on the organiser's "Kicksmash can't reach
  Tim" list asks "Played before as Tim? Sign in as Tim." and "That's me" signs that record in, so Tim
  makes no second Tim; the line says "they sign in as themselves" when that is true of every name on it
  (D6, DECIDING rules 7 and 34).
- **The privacy page names the unreached line (the owner, 16 October 2026; no migration).** Under
  "What we keep", `/privacy` now says that an organiser can see the first name of a past partner from
  the last 60 days whom Kicksmash cannot reach, and that Kicksmash cannot reach them, while their match
  has a place open (DECIDING rule 7). The 60 comes from `PARTNER_WINDOW_MS` through `legalValues`, and
  `tests/legal.test.ts` checks the line in three languages. The line says that an email counts only
  while its switch is on, because `channelOf` names a player who switched it off. The review of the
  same day found that the `km_by_name` line named only "That's me", while "I'm in" on an invitation to
  a place kept for a past player's record sets the cookie too: the line now names both, and the test
  fails when a third caller of `markSignedInByName` appears. The page's date is 16 October 2026. The
  owner also kept the reading of D5: each answer reaches a player once, by its own email where the
  address works, else on the first channel they gave.
- **The owner's decisions of 28 October 2026 on sessions (no migration).** Three answers, built in one
  change.
  - "A session by name ('That's me') can delete that player's account today, and the deletion cancels
    that player's upcoming matches. Close this gap?" The answer: "Close it (Recommended)". A session by
    name that proved nothing gets `proof_required` from `deleteMyAccountAction`, the one door that
    deletes an account (no API route, bot command or MCP tool does). My matches shows no button to it,
    only why, and the doors on the page that prove the player: the email code, Telegram.
  - "May a sign-in last one year after the last visit, and may every browser get 'Not you? Sign out'?"
    The answer: "Yes, both (Recommended)". A full sign-in gets a new year at most once in 30 days, from
    the day `km_has_id` carries, with no read (`POST /api/me/session?do=renew`, `session_renewed`). A
    sign-in by name still ends a year after it began: its mark and its restore seal carry the end, so
    the restore no longer gives it a new year. "Sign out on this browser" stands under the player's
    name on My matches and at the foot of the header's ⋯ menu ("Signed in as Tim", only while the menu
    is open). It removes the cookies, the restore seal and this browser's push subscription, stamps
    the browser (`km_signed_out`), and from then on every restore seal and manage cookie the browser
    held from before opens nothing. The personal link, and a home-screen icon that opens it, still
    sign a signed-out browser in; the confirm and the privacy page say so, and the personal-link page
    has no sign-out. The privacy page says it in three languages, and `tests/legal.test.ts` holds each
    new promise.
  - A fact of DECIDING rule 34, found in review: every notification carries the personal link, so a
    session by name that proved nothing gets no notifications (`proof_required`, no reminder switch).
  - The counters that come with them, each request's in one statement after the answer:
    `view_anon_<class>`, `view_known_<class>`, `signin_ua_<class>`, `session_dead`, `passkey_shown`,
    `passkey_not_now`, `session_renewed`, `signout` (docs/OPERATING.md, "Finding the jar").
  The other two questions of the day, the sign-in in a browser that has never seen the player and the
  saved passkey above the keyboard, are separate changes.
- **The passkey above the keyboard in the player's own name field (28 October 2026, no migration).** The
  owner's decision, DECIDING rule 39: "May the player's own name field offer a saved passkey above the
  keyboard ('Tim', then Face ID)?" — "Yes, own name field (Recommended)". In a browser that knows
  nobody, the phone shows the player's name above the keyboard, and Face ID signs the browser in as that
  record. It is not the declined design A ("Then it should be B"): a passkey and Face ID prove the
  player, and a phone model does not. The own name field carries the token, in the match page's join
  forms, the create form, a crew's join and a competition's entry; another person's field never does.
  The partner's own name on a competition's claim card carries it too. The page carries its own
  ten-minute challenge and its end, so a view costs no read and no call (`src/lib/passkeys/page.ts`,
  `src/lib/passkeys/autofill.ts`, `src/components/PasskeyAutofill.tsx`). The browser never hands the
  phone a challenge in its last 30 seconds: a tap gets new options instead. Each saved passkey tells the
  player: "A phone now signs you in: iPhone, Safari. Not you? Remove it on My matches." The inbox always
  keeps it, and the own channel gets it while "Match changes" is on; the privacy page says so.
  "Remember me on this phone" asks `getClientCapabilities()` first, because Chrome on iOS 26.2 may say
  no to the older check. Counter `signin_passkey_autofill`; kill switch `PASSKEY_AUTOFILL=off`
  (docs/OPERATING.md), which also ends the autofill on pages that were open before it. **Still owed: a
  test on a real iPhone.** Safari, Chrome on iOS, a private tab and the home-screen icon, on iOS 17, 18
  and 26. It must show that "given-name webauthn" keeps the browser's own first-name suggestion and
  shows the passkey, that Join still works, and that the button "Sign in with Face ID or fingerprint"
  works while the autofill waits. It must also show whether iOS offers the passkey on the first tap
  when the request starts after that tap (a page whose challenge ran out), and that "Remember me on
  this phone" shows in Chrome on iOS 26.2. The browser suites prove it in Chromium only.
  **The new-phone notice keeps the gate (option B).** The question "May a player switch the new-phone
  notice off?" named two sessions that are not the player's: a shared phone and a forwarded link. The
  owner's rule of the same day, "assume phones are never shared. period", settles the first: no shared
  phone needs option A. A session decided the second on 28 October 2026: the notice keeps the gate of
  "Match changes" (one gate, no new code). A personal link is a full sign-in, so whoever holds a
  forwarded one can do all that the player can do on My matches, and the way out is "Reset link". A
  reset does not remove a passkey, but My matches lists every passkey under "Phones that remember you",
  with Remove, on the same page. Option A would add a path beside the notice gate for one rare case. The
  owner can ask for option A: the own channel then always gets the notice, with quiet hours, also with
  "Match changes" off (DECIDING rule 39).
- **The device hint, part 1: the key, its table and its duties (the owner, 28 October 2026; migrations
  0102 and 0103).** The question was: "Which design do you want for the sign-in in a browser that has
  never seen the player?" The answer was: "I like A, obviously the fingerprint needs to include more than
  just iphone model… is it really just the iphone model? Then it should be B." B is the scoped device
  hint "Welcome back, Tim?". A was the automatic sign-in by fingerprint, which the owner declined because
  two iPhones of one model look the same. Part 1 keeps the key and asks nothing yet. At a join of the
  player's own record and at every sign-in into a record, the browser sends what it tells every site
  (our own few lines, no library) in the request of that act. The server checks each value and makes an
  HMAC-SHA256 key with a secret derived from `SESSION_SECRET` for the purpose `device-hint:v1`. It keeps
  the key, a label ("iPhone") and two dates in `device_hints`, three a player at most, and never the
  values. It keeps nothing for a browser in a European time zone, or while `DEVICE_HINTS` is `off`. A
  merge moves the keys, an account deletion deletes them, the disposal job ignores them, and the hourly
  job deletes a key one year after its last use. The download of a player's data lists the label and the
  two dates. My matches lists the phones under "Phones we recognise", with "Forget this phone", and the
  operator's read-only door never sees a key. `forgetDeviceHints(db, playerId, key?)` also serves
  "Sign out on this browser" (the entry "Design B on today's main" below). Counters: `hint_saved`,
  `hint_collide`, `hints_pruned`. The privacy page says what the key is, why, how long and how it goes, in three languages; "No tracking"
  now reads "No tracking across other sites", and the page's date is 28 October 2026. Its line on the
  law now names the legal basis: our agreement with the player for the app, and our legitimate interest
  for the key. The lasting objection to the key is part 3, "Don't recognise my phones".
  `src/lib/domain/hintSignals.ts`, `src/lib/domain/deviceHints.ts`, `src/lib/deviceHint.ts` and
  `src/lib/deviceSignals.ts`; proven in `tests/device-hints.test.ts`, `tests/device-hint-doors.test.ts`,
  `tests/legal.test.ts`, `tests/readonly.test.ts` and `e2e/passkeys.mjs`. Part 2, the question itself,
  is the next entry.
- **The device hint, part 2: the question "Welcome back, Tim?" (the owner, 28 October 2026; DECIDING rule
  40; no migration).** The question was: "Which design do you want for the sign-in in a browser that has
  never seen the player?" The answer was: "I like A, obviously the fingerprint needs to include more than
  just iphone model… is it really just the iphone model? Then it should be B." A browser that knows
  nobody opens a match that is not called off and has not started. The page reads one row at most: does
  a record that it shows (a seat, a waiting place, a held place that keeps a record) have a key from the
  last year? Only then does the browser send its values, once for each match in a tab. For exactly one
  record of that key, the page asks "Welcome back, Tim?". "It's me" signs in as "That's me" does, with
  the same rule, rates and session by name. A record that can prove itself gets only its own doors: the
  email code, Telegram, Face ID. "Not me" deletes the key of that phone from that record; the record's
  next join or sign-in from a phone with the same key keeps it again, so the question can come back. No
  record, two records, the organiser's unreached list, a crew member with no place and a "second Tim" (a
  record made in the last seven days that has never sat beside another person in a match that has
  already started) get no question. The answer is a first name, never an id, a key or a value. Twenty
  questions a day for one address, 100 a day for one match, and "It's me" takes both before it reads
  anything. A browser in a European time zone writes nothing to the tab and sends nothing. Counters: `hint_asked`, `hint_doors`, `hint_yes`, `hint_no`, `hint_ambiguous`, `hint_fresh`. The
  privacy page says that the browser sends its values once and that we keep nothing of them, that we ask
  only about a name the page shows, and that "Not me" deletes the key; the cookie line names "It's me".
  `src/lib/domain/deviceHintAsk.ts`, `src/actions/deviceHints.ts`, `src/components/WelcomeBack.tsx`;
  proven in `tests/device-hint-ask.test.ts`, `tests/device-hints.test.ts`, `tests/legal.test.ts` and
  `e2e/device-hints.mjs` (a join in one browser; no question in a second while the record has only a
  match to come, and none in Europe/Madrid; then a seat beside Kai in a match under way, and the
  question and "It's me" in a second browser with the same screen, language and zone; nothing in a
  third with another screen; the question in Russian and Spanish).
- **The device hint, part 3: "Don't recognise my phones", and a phone is never shared (28 October 2026;
  in migration 0102, which has not reached production).** The owner's decision of the day was: "Which
  design do you want for the sign-in in a browser that has never seen the player?" The answer was: "I
  like A, obviously the fingerprint needs to include more than just iphone model… is it really just the
  iphone model? Then it should be B." B saves the key with no tap, under our legitimate interest, so
  Thai law (PDPA s.32) gives the player a right to object for good. A session decided the switch under
  standing order 3: it is routine compliance, and it costs least before the migration ships. The column
  `players.hints_off` is in the same migration as the table (0102, made again with drizzle-kit; the
  grants of the read-only role, 0103, show the column). On My matches, under the remembered phones,
  "Don't recognise my phones" deletes every key of the player at once, keeps the moment, and counts
  `hint_objected`. The switch shows with no phone too, while the deployment keeps keys (`DEVICE_HINTS`
  not `off`), so a player can object before the first key and after "Forget this phone" took the last one.
  While it is on, the save of every door inserts nothing, inside its own one statement, with no extra
  round trip, and "Welcome back, Tim?" never offers that record. Off, the next join or sign-in keeps a
  key again. The mark covers one record. A join from another browser that knows nobody makes a new record
  with its own key, until a sign-in there joins the two records. To link them without that sign-in, we
  would have to recognise the phone, and that is what the player objected to; the privacy page says
  this limit. A session by name that proved
  nothing cannot change it either way, and the block says why and names the door below that proves the
  player. That follows the owner's answer to "A session by name ('That's me') can delete that player's
  account today, and the deletion cancels that player's upcoming matches. Close this gap?": "Close it
  (Recommended)". A merge keeps the mark when either record has it, with the earlier moment, and then
  keeps no key. An account deletion clears it. The download lists it (`player.hintsOff`). The privacy
  page names the switch where it names the key, says that it lasts until the player switches it off, and
  says it in the rights and on the short page, in three languages. The same day the owner set a standing
  design assumption: "assume phones are never shared. period" (DECIDING, "A phone is never shared"). Two
  answers of the day meet it. To "May a sign-in last one year after the last visit, and may every
  browser get 'Not you? Sign out'?" the owner said "Yes, both (Recommended)". The person who taps "Not
  you?" holds their own phone, so a key saved during that session belongs to the holder, not to the
  record. So the sign-out forgets that browser's key from the record it leaves (`forgetDeviceHints`, one
  delete; the entry "Design B on today's main" below). The personal link still signs a browser in after
  the sign-out, as before. To "May the player's own name
  field offer a saved passkey above the keyboard ('Tim', then Face ID)?" the owner said "Yes, own name
  field (Recommended)". That change left the question "May a player switch the new-phone notice off?".
  The question named a shared phone and a forwarded link. No shared phone needs option A, so the
  shared-phone half adds no reason for it. A session decided the forwarded-link half: the notice keeps
  the gate (option B; the entry "The passkey above the keyboard" gives the reasons, and the owner can ask
  for option A).
  `src/lib/domain/deviceHints.ts` (`setHintsOff`, `saveDeviceHint`, `capHintsSql`),
  `src/lib/domain/deviceHintAsk.ts` (`hintCandidates`), `src/actions/deviceHints.ts` (`hintsOffAction`),
  `src/components/MyHints.tsx`; proven in `tests/device-hints.test.ts`, `tests/device-hint-doors.test.ts`,
  `tests/device-hint-ask.test.ts`, `tests/legal.test.ts` and `e2e/passkeys.mjs`.
- **Design B on today's main: the sign-out forgets this phone's key, and the passkey above the keyboard
  keeps it (28 October 2026; no migration beyond 0102 and 0103).** Design B now stands on the two
  changes that main merged the same day, "Safer sign-in" and "The passkey above the keyboard", each with
  its own decision of the owner. "Which design do you want for the sign-in in a browser that has never
  seen the player?": "I like A, obviously the fingerprint needs to include more than just iphone model…
  is it really just the iphone model? Then it should be B." "May a sign-in last one year after the last
  visit, and may every browser get 'Not you? Sign out'?": "Yes, both (Recommended)". "May the player's
  own name field offer a saved passkey above the keyboard ('Tim', then Face ID)?": "Yes, own name field
  (Recommended)". "A session by name ('That's me') can delete that player's account today, and the
  deletion cancels that player's upcoming matches. Close this gap?": "Close it (Recommended)".
  "Sign out on this browser" sends the browser's device values (none in a European zone), and the same
  request deletes the key of this browser from the record that signs out, in one statement, counted as
  `hint_signout` in the one upsert of `signout`. It is the one exception to "The sign-out changes nothing
  else" (DECIDING rule 34), for the reason in "A phone is never shared": Bob taps "That's me" on Tim's
  seat on Bob's own phone, and Tim's record no longer keeps Bob's phone. The server finds only the key
  that the values at the tap make. A key that the phone kept under other values (another zone, other
  languages, another text size, or a European zone now) stays until "Forget this phone" or the yearly
  prune. The privacy page says so, with that limit, in three languages, and a unit test proves the limit.
  `passkeySignInAction(answer, o)` takes one options object: `o.via` ("autofill")
  names the counter, `o.hint` carries the device values, so the autofill's sign-in keeps the key as the
  button's does. Every sign-in door counts with its user agent in one statement and keeps the hint
  after it; "It's me" counts `hint_yes` in that statement, and the question's counters share one upsert.
  On My matches, the locked "Don't recognise my phones" and the refused deletion name the same doors
  that prove a session by name. The new-phone notice keeps the gate (the entry "The passkey above the
  keyboard"). `src/actions/identity.ts` (`signOutAction`), `src/lib/deviceHint.ts` (`forgetKeyOf`),
  `src/components/SignOut.tsx`, `src/actions/passkeys.ts` (`PasskeySignInOptions`); proven in
  `tests/device-hint-doors.test.ts`, `tests/legal.test.ts` and `e2e/device-hints.mjs`.
- **The device key, second version: a test picture, a 3D shape, a test sound and five settings, and a
  report in counts (the owner, 30 October 2026; DECIDING rule 40; no migration).** The decision of 28
  October 2026 stands: "Which design do you want for the sign-in in a browser that has never seen the
  player?" The answer was: "I like A, obviously the fingerprint needs to include more than just iphone
  model… is it really just the iphone model? Then it should be B." So the key still only leads to
  "Welcome back, Tim?", never to a sign-in. On 30 October a session advised against more values: they add
  little, and they change the key at every iOS update. The owner's answer was: "I want them anyway." The
  browser now also sends a short SHA-256 hash of a small fixed drawing, of the WebGL renderer with a
  small 3D drawing, and of a short sound rendered offline, never the picture or the sound. It also sends
  the contrast, inverted colours, reduced transparency, hour cycle and locale settings. Each is
  optional and "na" when the browser lacks it or a test throws. A test still running at the 150 ms
  limit makes the whole read null, so the act sends no values and no key holds a timing. Every
  platform runs the three tests, the iPhone, the iPad and Safari too. A review of 30 October found that
  Safari may add noise that differs between the browsers of one iPhone, and a session first made the
  iPhone run no test. The owner was asked: "On an iPhone, Safari may add random noise to the drawing,
  3D and sound tests, so one iPhone could give a different key in Safari, Chrome and the home-screen
  icon. What should the iPhone do with the three tests?" The owner answered: "On everywhere". The
  known risk: one iPhone can then keep several keys, and the question, "Not me" and the sign-out's
  forget can miss there. The report shows it: on `?label=iPhone`, keys near three for each player with
  almost no shared key suggest noise (DECIDING rule 40). "It's me" and "Not me"
  send exactly the question's values. A European browser still runs nothing. The key is `v2|…`;
  production held no key, so none had to match. The read is asynchronous now, and every door waits
  for it. The owner also asked: "check the digital footprints
  for all current users, how many uniques and how many are indistinguishable?" On 30 October production
  held 0 keys for 21 players, so the answer was "none yet". `GET /api/admin/hints-stats` answers it from
  now on, in counts only: players, keys, distinct keys, unique and shared keys, the players who share a
  key, and the group sizes, with `?label=iPhone` for one label. Its counts are exact: with few keys,
  they and the read-only door together show which named players share a key, so the two are never
  joined, and hiding small groups is the owner's decision. The privacy page names the test picture,
  the 3D shape and its graphics chip, the test sound and the clock settings, says that they never
  leave the browser, that every browser outside Europe runs the tests, an iPhone too, and none in a
  European time zone, and that an update of the phone's system or browser can change the key; its date is 30 October 2026. `src/lib/deviceSignals.ts`, `src/lib/domain/hintSignals.ts`,
  `src/lib/domain/deviceHints.ts` (`hintKeyStats`), `src/app/api/admin/hints-stats/route.ts`; proven in
  `tests/device-hints.test.ts`, `tests/hints-stats.test.ts`, `tests/legal.test.ts` and
  `e2e/device-hints.mjs` (an iPhone's words in Chromium send three hashes, the same in a second browser).
- **One message for the crew, and a button on each held row (6 November 2026, no migration).** Erik
  held three places one at a time and sent three WhatsApp messages, because the page opened a
  personal link after each hold. The owner answered "Build A and C" (DECIDING rule 34). "Played with
  you" in the open spot now picks several names, and one button holds them in one request. Nothing
  opens by itself after a hold. Under the line-up, and on the share page after a new match, the
  organiser gets one message with the plain match link for every held player who can take the place
  from it. A quiet WhatsApp link sends it through WhatsApp's own picker, and "Copy this message" copies all
  of it. "Send all invites in one message" stays, and its Copy now copies the whole message too. Each
  held row shows "I'm Danny" to a browser that may take it, and one tap does it: a place held by name;
  a record with nothing to prove, which also signs in by name; the record's own browser. A record that
  proves itself shows its own doors first. A place with a typed email or phone, and one of two held
  places of a name, keep their personal link only. The typed name stays as the second way. A session
  by name that proved nothing gets no "Played with you", and its holds keep no record. The small share
  buttons are two columns now, so WhatsApp and Telegram fit a 390 px phone. `src/lib/domain/heldRow.ts`;
  proven in `tests/held-row.test.ts`, `tests/held-record.test.ts`, `tests/past-players.test.ts`,
  `e2e/core.mjs` and `e2e/player-states.mjs`.
- **Fewer starts on the Vercel plan: the court reader every 30 minutes in the day, and a push job that
  asks first (7 November 2026, migration 0104).** Kicksmash used about 6 to 7 minutes of the Hobby
  plan's active CPU a day, 95% of the account's 4 hours a month, nearly all of it on the scheduled jobs.
  The owner answered "A and B, go ahead". A: "Run the court reader less often. Run it every 30 minutes,
  and only from 06:00 to 23:00 Thailand time." Each club is now read every 30 minutes from 06:00 to
  23:00 in its own zone (Bangkok and Singapore; DECIDING rule 35), a run every 15 minutes, twelve clubs
  a lane. B: "Start the push job only when something is due. The database checks first, and it calls
  the app only when a notification waits." pg_cron still ticks every five minutes, but the job asks
  `kicksmash_push_due()` first, a superset of what the route does that says yes on any error of its own,
  and calls `/api/cron/push` only on a yes. The court reader rides that job, so its turn is one of the
  clauses, with the app's own test for a club it may read. A Telegram card of a started match is now
  refreshed once after the start, not read on every tick for a day. The push job's starts fall from 288 a day to about 75, all the jobs' from 457 to about 245,
  and Playtomic's requests from about 3,650 a day to about 1,630. The job writes its tick, so the
  service board judges pg_cron by the tick and the app by its last run, with eight hours for a quiet
  night. Measured on the build machine: a push tick with nothing due is about 10 ms of CPU, and the
  first call of a fresh server about 2 s (docs/OPERATING.md). `src/lib/ops/cronJobs.ts`,
  `src/lib/booking/scrape.ts`, `drizzle/0104_push_job_gate.sql`, `src/lib/ops/services.ts`; proven in
  `tests/push-gate.test.ts`, `tests/cron-jobs.test.ts`, `tests/scrape.test.ts` and
  `tests/services.test.ts`.
- **The buttons on the match page do what they say (9 November 2026).** The owner asked: "check all
  the buttons in the app so they are actually doing what they are supposed to do". Two audits checked
  the match page, one for the organiser and one for the player. These are the fixes.
  - The edit form sends only the fields that the person changed. Before, a save sent every field as it
    was at the first page load. A note-only save took the match off the venue board, put back a
    venue that a player had changed, or made a grown tournament smaller. Open and Cancel start the
    form from the page again.
  - The edit form shows no "Players you already have", because it held nobody. A refused edit names
    its cause: a match called off, or a tournament smaller than its list.
  - "Cancel match" goes away when the match is over, and the server refuses it. The Telegram button
    "We didn't play" still calls a match off after it ends.
  - The organiser on the organizer link can set "Paid". Before, each tap failed with no word.
  - A refused tap now shows its line: Cancel match, Banter, Remove, Keep the record, Paid, I booked it,
    Undo, Make it weekly, Remove the photo, and the email field with its switch.
  - A held place whose address asked for no email says so. It no longer shows "Invite emailed" or
    "Reminded by email", and the reminder job skips that address.
  - The reserve form says that Done emails the invite at once when an address is typed.
  - The email help, the cancel question, the push help, the banter help and both email switches say
    what they really do. Each email switch now reads "Email me about all my matches". The two switches stay two; merging them
    is part of a screen change for the owner.
  - Join requests show only while the match is open, with other help where the match has no waiting
    list. The share page uses the full-match text, as the match page does.
  - A tournament that is called off has no "Delete round", and the server refuses it. The edit form's
    help names the night's own format.
  - The Telegram share carries the link once. The phone's own share no longer cuts the start off a
    personal link in the text.
  - A wrong organizer link says that it did not work.
  - A player on the waiting list sees no "Leave waitlist" after the start, because the server refuses
    it. The personal link of a match that is over offers no "I'm in" and no "Can't make it".
  - "Can't make it" asks first, except for the second tap after the email's own link. That link now
    says one line: tap Can't make it below.
  - A place held for the player's own record says Join and asks no level. The open spot says "Ask to
    join" where the tap only sends a request, and says why.
  - "Be their partner" shows only where the server lets the player in. The server now checks the name
    and the level before it makes a record.
  - "Danny is in this match" names the way in when Danny has no door to sign in with. The calendar
    resend names the daily limit, and the invite page asks for no calendar where mail is off.
  The owner still decides these: a "Confirm score" button, a confirm or a dispute of a score, a
  calendar button on the match page, and merging the two "one message" blocks and the two email
  switches. `src/lib/editMatchForm.ts`, `src/lib/errorLine.ts`,
  `src/lib/domain/joinState.ts`, `src/lib/share.ts`; proven in `tests/button-truth.test.ts`,
  `tests/match-edit.test.ts`, `tests/group-line.test.ts`, `tests/seated-doors.test.ts` and
  `e2e/levels.mjs`.
- **The buttons on create, home, My matches, clubs, groups and series do what they say (9 November
  2026).** The owner asked us to check every button in the app. This part fixes what the audit found
  on these screens. The club's manage form clears an emptied field: it sent no key for an empty field,
  so the old booking link came back after "Saved". The create form refuses more names than free
  places, and it says how many fit. Before, the extra names went without a word. A closed full match
  says "Full", not "Full · waitlist". A club search hides the city cards it found nothing in, and
  /clubs and an empty club board show each door once. The claim screens, the crew help and the
  feedback help say only what happens. Each refusal now shows its cause: delete account, reset link,
  email me this link, notices, name, level, ranking, the claim code, "When do you want to play" and
  feedback. A crew admin's Remove and "Yes, these are mine" ask first. The thank-you for a note knows
  a player's own address and phone, as the answer does. `src/components/ClubManageForm.tsx`,
  `src/actions/events.ts`, `src/lib/feedback/store.ts`; proven in `tests/club-manage-clear.test.ts`,
  `tests/new-match.test.ts` and `tests/feedback.test.ts`.
- **Buttons that do what their words say: the coach's book, the tournament, the chat bot and the
  emails (9 November 2026).** The owner asked: "check all the buttons in the app so they are actually
  doing what they are supposed to do". An audit read every button and found eighteen faults; this
  change fixes them. The PromptPay keypad in Telegram takes thirteen digits, and the book refuses an ID
  that no bank reads. A lesson notice by email or push opens the student's lessons or the coach's
  students screen, under a label that says so, and a tournament notice has its own label.
  "No thanks" on an offered spot offers it to the next student at once, on the web and in Telegram.
  "✓ Paid" and "Not paid → Paid" change only the tapped button, also under a QR photo. A second tap
  does not send the student a second message. A player cannot withdraw from a category after its draw
  is done or after the last day, and the question says what happens to the spot.
  These buttons now ask once before they act: the student's Cancel and "Take a package" in Telegram,
  "✕" on a package, "Remove" on a helper, and "We didn't play", which says that every player is told.
  The opt-out page asks before it stops email, with a button that posts. So a mail scanner that opens
  the link changes nothing, which is the promise `src/lib/notify.ts` already made for "I'm in".
  "Clear the draw" asks a real question and goes once a match has a result. Each error on the coach's
  pages names its cause (`src/lib/coach/errorKey.ts`), and refusals that were silent show on the screen.
  A Telegram tap whose handler fails gets an answer, and a tap on a cancelled match says "Cancelled".
  Proven in `tests/coach-buttons.test.ts`, `tests/button-screens.test.ts`, `tests/coach-taps.test.ts`,
  `tests/score-nudge.test.ts`, `tests/competitions.test.ts` and `tests/hardening.test.ts`.
- **"Play again" keeps the players (9 November 2026, no migration).** The owner reported: "when erik
  clicked play again, he had to add the players again". The new match had only Erik, and Erik held
  Jakob, Nicolai and Tim one at a time. Now the tap holds a place for each player who sat in the last
  match. Each place keeps the player's record, as a "Played with you" pick does. The places follow the
  old seat order, and the open places of the game limit them. The game, the organiser's seat, the round
  and the places are one transaction, with one rate check for all the places. A second tap holds
  nobody twice. A session by name holds by name only. A player with a channel still hears once, and
  the message now says "A place is held for you". The organiser lands on the new match, with the line-up
  and the one message for the held players. Counter: `play_again_held` (DECIDING rule 37).
  `src/lib/domain/playAgain.ts` (`holdLastPlayers`, `playAgainTap`), `src/actions/events.ts`,
  `src/lib/notify.ts`; proven in `tests/play-again-holds.test.ts` and `e2e/viral.mjs`.
- **The booking link field takes a pasted invitation, and says when it finds no link (9 November
  2026).** The owner reported: "when I edit a match I can't add booking link so each player knows where
  to pay their share?" An organiser saved the edit form four times, and the match still had no link.
  The server kept only a bare link and turned any other text into no link, with no word to the
  organiser. A share message from an app ("Join my game on The Padel Society! https://…") is such a
  text. Now "Court booking link" on the create form and the edit form keeps the text's first
  made-to-share link, else its first link. A bare link and a bare host work as before. A text with no
  link refuses the save, and the form says so under the field. The help text now says that a game's
  invitation goes here, and that on The Padel Society or Playtomic each player pays their own share
  there. "Play again" still does not copy an invitation to last week's game. `bookingLinkOf` in
  `src/lib/domain/bookingLink.ts`; proven in `tests/booking-link.test.ts`.
- **What a player may change, a whole export, and no export by name alone (9 November 2026).** The
  owner decided three questions of the button audits (DECIDING rules 7 and 34).
  - "Players edit only time/place/note": a seated player who is not the organiser changes the day, the
    time, the length, the place, the court, the map and the note. The server refuses any other field
    from such a player (`organiserOnly`), and the form shows only these. The organiser keeps every
    field, by the session or by the manage link. The help says that a new note tells nobody.
  - "Export holds everything": "Download my data" now holds the wishes, the feedback notes, the coach's
    page and lessons, the asks to join, the recovery email, the chat ids, the email switch, the level
    checks and more. Each table about a player is in the file or out of it with a reason
    (`tests/export.test.ts`). It costs 19 more bounded reads a file, 23 for a coach, on a cold path.
  - "Name-only session: no export": a session by name that proved nothing gets no file
    (`proof_required`). My matches says why and names the doors that prove it. The privacy page and
    /about say so in three languages.
  `src/lib/domain/events.ts`, `src/lib/domain/profile.ts`, `src/app/api/me/export/route.ts`; proven in
  `tests/player-edit-fields.test.ts`, `tests/export.test.ts`, `tests/legal.test.ts` and `e2e/core.mjs`.
- **One share, and quieter screens for the organiser (9 November 2026).** An audit counted 4
  WhatsApp links on Erik's match page, and 3 of them sent the same match link with 3 different
  messages. The owner chose "Bottom bar": the bar's WhatsApp button is now the only share for the
  organiser and every seated player. One pure function writes its message by the state of the match:
  the held players, the open spots, the line-up when full, or the result (`shareMessage` in
  `src/lib/domain/groupLine.ts`). Telegram, Copy link, the QR code and the story image are under
  "Other ways to share". The organiser's "Leave" is "Give up my place" in Organizer tools. These went:
  the Share card, the box of the held players' message, "Send all invites in one message", the
  WhatsApp link of the unreached line, and the second email switch. The share page after a new match
  shows the link, WhatsApp, Copy link and "Go to match", and the rest under "More options". The create
  form shows the day, the time, the venue and Create above the fold; the length, the court, the map
  link, the time zone, the level and "Tournament instead" are under "More options". My matches keeps
  its settings behind one "Settings" line. After a match there is one primary and no "Create your own
  match" for the people in it. DECIDING rule 1 holds the owner's three answers. Proven in
  `tests/group-line.test.ts` and in the browser suites core, player-states, levels, clubs, venues,
  viral, americano, pairs, series, agents, groups and formats.
- **The numbers of a filmed match, and "My stats"** (the owner, 22 November 2026). The reel engine sends
  the numbers that passed its check (the fastest shot, games in a row, points won on serve) through
  `POST /api/admin/match-stats`; `match_stats` keeps one row for a player, a match and a kind. The match
  page shows them, My matches shows a player's bests and leads to `/me/stats`, a public profile shows
  the bests, and a club's ranking page shows the club's records. A number known to worse than 10% is
  refused. Since 23 November 2026 every number is kept for every player by default, the heart rate
  too, and every player is in the rankings: "Remove me from rankings" and the switch "Keep my heart
  rate" on My stats are the ways out, one tap each. Proven in
  `tests/match-stat-kinds.test.ts`, `tests/match-stats.test.ts` and the browser suite viral. Not built
  yet: the reel flow that fills the table with no person in the loop (today the operator sends the
  numbers of a match after the reel's check).
- **"Film this match. Get a reel."** (the owner's screens 1 and 2 of the reel flow, 22 November 2026).
  Before a match starts, its own players and organiser see one dark block on the match page, and it
  leads to `/film`: four instructions with the drawing of the court (behind the back glass with the
  service line level, 4K at 60, the phone's own camera at 0.5× on its side, record before the first
  serve). The page reads no database, is in the sitemap in three languages and carries `HowTo` data.
  It says the truth of today under "After the match": the player keeps the video and says so through
  the feedback line, and a person starts the reel. Proven in `tests/codes.test.ts` (a page name of
  four characters can never be a match code) and the browser suite viral. Not built yet: screens 3 to
  8, where a player chooses the video and the reel comes back with no person in the loop.
- **The reel plays on the match page** (the owner, 23 November 2026: a player opened the filmed match and
  found no reel). `match_reels` keeps where a match's reel is; the players and the organiser of the
  match see the tall reel play in place, with "Save, for stories" and "Save, wide", for 30 days. The
  files are on the reel host: a Modal web function over the store (`scripts/highlights/modal/serve.py`)
  that answers a phone's requests for parts of the file, under a token that is the only key. Its daily
  job deletes a reel after 30 days and a player's match video after 7. **Replaced on 19 December 2026**
  (DECIDING rule 41, the owner: "Stop the deletion for reels"): a reel now plays and stays on the store
  with no end date; the daily job deletes only the match video, after 7 days. Today the operator writes the
  row (`POST /api/admin/match-reel`). Proven in `tests/match-reel.test.ts` and the browser suite viral.
  Not built yet: the engine runs with no person in the loop.
- **A player sends the match video** (the owner, 23 November 2026: "allow players to upload to our Modal
  rented server ... and we delete it after 7 days", and a link as the second way). After a match that is
  over, and for two weeks, its players see "Did you film it? Make the reel." "Choose the video" sends
  the film from the phone to the reel host in parts; an upload that stopped goes on where it was, from
  any of the four phones. "Paste a link" keeps a shared link from iCloud, Google Drive, Dropbox or
  OneDrive. The owner hears "A match video is here" on Telegram. The privacy page names both, with
  their days. The store's weight is on the service board against the 1 TiB a month that costs nothing,
  and at 85% the owner gets Telegram and an email. Proven in `tests/match-reel.test.ts`,
  `tests/store-alert.test.ts`, `tests/legal.test.ts`, the browser suite viral, and with a real 65 MB
  file against a test copy of the reel host (the joined file equal to the source, byte for byte). Not
  built yet: the engine with no person in the loop.
- **Two ways to send the video, the player's choice** (the owner, 23 November 2026). The card shows the
  full reel first, marked "Best", with four check marks, and the fast reel with two check marks and
  three crosses: no score in the corner, no numbers, no fastest shot. "Make a fast reel" runs on the
  phone: the Rally Finder's core reads the film's sound, finds the rallies, and cuts the best points
  and the loudest reactions out of the file with no loss of quality; only that cut goes up. A file the
  phone cannot read is said in words. On an iPhone the card says to choose the film from the Files
  app, because an iPhone converts a film that a page takes from the photo library. Proven in
  `tests/fast-plan.test.ts`, `tests/match-reel.test.ts` and the browser suite viral, with a synthetic
  film of three rallies. Proven on 24 November 2026 with a real film: a 90-minute 4K match on an
  iPhone gave 200 s of clips (1.5 GB). The reel from the clips is `scripts/highlights/fast_reel.py`,
  run by a session that the arriving clips wake (the note desk); not yet a job of the reel host.
- **The reader's grants no longer pile up** (the owner's decision A, 23 November 2026). Each schema
  change wrote a full copy of the read-only role's grants, 17 KB, into every function of every
  deployment: 18 copies, 0.27 MB. The older ones keep the role alone now
  (`scripts/reader-grants-stub.mjs`, held by `tests/readonly.test.ts`), the heaviest route went from
  8.03 to 7.8 MB, and the limit of a route is 8.0 MB again. Production was not touched: a migration is
  applied by its date, never by its text.
- **The line-up of a played match, put right** (the owner, 24 November 2026). For a match, never a
  tournament, until seven days after its end: the organiser and the players add a name or a past
  player to an open place, change who holds a place, and remove a player or a hold. A person who is
  signed in and not in the match taps "Add me" on an open place, or "I played instead of Bo". The
  player who loses the place gets a notice that names who did it. Every change is a line in the
  match's activity. The score's pairs offer held places, and a saved pair seats them. A change after
  the organiser's score keeps the pairs and moves the levels again. The rows show the controls once
  the match is over. Proven in `tests/lineup-fix.test.ts` and the browser suite core. No migration.
- **A calmer match page, and one feedback button on every screen** (the owner, 25 November 2026, on two
  players' notes: "remove the floating whatsapp share, its not good design" and "its like a newspaper!").
  The WhatsApp share left the bar at the foot of the screen. It is now one card in the page: the WhatsApp
  button, and "Other ways to share" under it. The bar keeps Join, Leave and the waiting list. Help sentences
  that a control already says went from the match page: the relative start time, "Padel match" beside the
  title, the court question's sentence, the "Stay updated" sentence, the reminder's, the group's, the photo's,
  "Play again"'s and "Make it weekly"'s lines, and the two lines of the film card. Organizer tools keep paste,
  edit and cancel open; the email switch, banter, "Give up my place" and the organizer link are behind one
  "More" row. After the match, the time is one line, so the reel and the result lead. "Remove" is red words at
  the end of a player's row. The footer's small "Feedback" link and the ten inline doors became one grey
  button at full width in every footer, "Tell us what should change", which opens the form in place. No
  function went, and no migration. Proven in the browser suites core, viral, seo and player-states.
- **Share to TikTok** (the owner, 26 November 2026: TikTok refuses a tool that posts only to the owner's own
  account). The reel page and the reel on the match page have "Share to TikTok": any player signs in with
  TikTok and posts the reel to their own account, by TikTok's Content Sharing Guidelines; @kicksma.sh posts
  through the same flow. Direct Post pulls the reel from our own verified address, which streams it from the
  reel host. No table and no migration: the token is in an encrypted cookie of about two hours. The app on
  TikTok is in the sandbox, so a post is private and the account must be private until TikTok audits the
  app, and only the app's test users can sign in: the button shows only while `TIKTOK_SHARE` is `on`. The
  sign-in uses PKCE. The footer has two links, Privacy and Terms. Proven in `tests/tiktok.test.ts` and the browser suite
  viral, against a fake TikTok. For TikTok's app review (26 November 2026): the scopes are `user.info.basic` and
  `video.publish` only; TikTok gets the reel's public version, `share.mp4`, never the tall reel, and a reel made
  before TikTok sharing says "make the reel again" and posts nothing; `TIKTOK_SHARE` also takes a list of match
  codes, so the reviewer sees the button on a demo match only; an account TikTok does not let in yet reads
  "TikTok sharing is in test. For now it works for invited accounts set to private."
- **A whole film becomes a reel with no person** (the owner's stage A, 27 November 2026). When a player's whole
  film ("Full reel") is joined on the reel host, Kicksmash answers with the job's start request, marked as a whole
  film, for a match of two pairs of two, as it does for clips. The job reads the film's sound only, chooses the
  stretches with the phone's own code, decodes them from the camera file, and goes on as the fast reel does, with
  the same bar on the match page and `share.mp4`. A score box, the winner of each point and the numbers appear only
  when the engine is sure; today it never is, so the reel says why in one line under it, in three languages. The
  note desk wakes only when no job starts or a step fails. No migration: the reason is in the ready row's note.
  Proven in `tests/whole-film-reel.test.ts`, `tests/fast-reel-start.test.ts`, `tests/match-reel.test.ts`, the
  browser suite viral, and one dry run on the 40 GB film of 24 November 2026 (`scripts/highlights/README.md`).

## The finish line

Proposed to the owner on 24 September 2026: Kicksmash is finished when each stakeholder in
`docs/VISION.md` is won for real, and again after that, by the vision's own test. Code alone does not
reach it; people using the app do.

| Stakeholder | Won when | On 24 September 2026 | On 11 October 2026 (production) | On 15 October 2026 (production) |
|---|---|---|---|---|
| Player | the match is played | 13 past matches: 3 filled, 3 of 3 scored; 10 never filled | 16 past matches: 3 filled, 5 with a score | 16 past matches: 3 filled, 5 with a score |
| Coach | a student books, moves or cancels, and the coach typed nothing | 2 lessons | 2 lessons, both from the web; none since | 2 lessons, both from the web; none since 14 September |
| Organiser | a weekend of 200 players runs from a phone | a rehearsal only | a rehearsal only: no serious tournament in production | a rehearsal only: no serious tournament in production |
| Club | an off-peak court hour is filled from Kicksmash | 0 live, 66 listed, 1 refused test claim | 0 live, 67 listed, none refused (the test claim was handed back to the directory) | 0 live, 67 listed, none refused |

None of the four is won yet. What stands between here and there, in order: real use through each loop (a tournament weekend, a
coach whose students book themselves, a club, crews that enter scores); reach (7 of 21 player records
have a channel on 15 October 2026, and WhatsApp one-to-one waits on the owner's Meta account and number); the
security steps at 100 real players (`docs/OPERATING.md`). Recommended with it: no new large feature
until real use asks for one.

## Next, in order

Decided 13 September 2026: **every stakeholder's experience made world class before a sixth channel.**
A new way to reach the same screens is worth less than making the screens right, and the stakeholder
whose experience was measurably broken is the first one in the vision. The coach's three pieces — a
setup that leaves a working assistant, the messages still reaching the coach's phone, and the events
that told nobody — landed that day, and drop-out refill the same afternoon. All four are under Built
above.

Reordered 14 September 2026, after two corrections. WhatsApp was written down as a coach's assistant
and nothing more; that conclusion came from proving the bot cannot sit in a group somebody else made,
which is true and says nothing about reaching a player one-to-one, which works. And demand signals
moved ahead of both remaining channels: finding a fourth is the thing a player cannot do in the app
today, and the counts say the channels are ahead of their audience — of 26 players, one has Telegram
linked and four have an email address.

1. **WhatsApp, one-to-one — built, waiting on an account.** The code is in `src/lib/whatsapp/`: the
   Cloud API client, the signed webhook, the hand-off link and the conversation, all off unless the
   environment is set. What is left: the two faults in the code (below), and the owner's account
   steps, which are a Meta business portfolio, a phone number that is not
   *currently registered* on WhatsApp — a new number, or an existing one whose WhatsApp account is
   deleted first, which cannot be undone and takes that account's chat history with it — and the
   webhook pointed at `/api/whatsapp/webhook`. That is the owner's to create, and nothing reaches a
   real person until they do. A private thread carries the whole of a player's
   loop: reply buttons to take or give up a spot, a list message to pick a time, Flows for a form the
   Mini App cannot match, the court as a map pin, a template for a reminder outside the window. The
   group part is carried by a person rather than a bot — the organiser pastes a link into the crew's
   chat, and each tap opens a conversation the player started, which costs nothing to receive, opens
   a 24-hour window, and is not counted against the 250-a-day limit, because that limit rations only
   the messages we start. Our replies in that window are service messages: the first 1,000 a month for each business number are free, then US$0.0113 each for a Thai (+66) number (Meta's pricing page, checked 12 October 2026; docs/OPERATING.md). Since 10 October 2026 the JOIN message takes the seat at once. That first message also hands over the phone number with permission, so nothing has to be
   collected in advance. The thread is not a card channel. A chat that the crew already has never
   gets a bot. Meta's Groups API makes only the business's own groups, and players join them by an
   invite link. Such a group holds eight people at most, needs an Official Business Account, and
   allows no edit of a message ("Next, in order", item 6). What the thread loses is real and worth
   saying: nobody sees "three of four" without tapping, and the group cannot
   enter a score. A separate adapter: the `CardChannel` interface does not fit the thread and must not
   be bent to it.
   The piece of code found missing on 25 September 2026 is built (26 September, under Built): the
   match's changes, a free spot, the score ask and the result card now reach a WhatsApp player as four
   utility templates, and a send that cannot go falls through to email and push. Beside the two faults
   below, what remains is the owner's, in this order: create the four templates in the three languages, with
   `node scripts/whatsapp-templates.mjs --create --yes` (`WHATSAPP_WABA_ID` and `WHATSAPP_TOKEN` set;
   the result card's picture header needs `--header-handle`, or `--sample` with `--app-id`) or by hand
   in WhatsApp Manager; wait until `--list` shows each one `APPROVED` and `UTILITY`; then set the
   WhatsApp variables in Vercel. Until then the card's promise is true for Telegram and email only,
   and the WhatsApp choice appears only once the number is set.

   Two open faults in the bot, written down on 12 October 2026 so they are not lost. The bot is off,
   so neither reaches a player today, and neither is fixed. Fix both before the bot goes on:
   - **The first JOIN from a current player makes a second record.** `handleWhatsappMessage` in
     `src/lib/whatsapp/bot.ts` finds the sender by number only (`findOrCreateWhatsappPlayer`). A
     player who already has a record on the web, and whose number we do not hold yet, gets a new
     record named by their WhatsApp profile: a duplicate. Only the "Stay updated" hand-off
     (`LINK-<code>-<ticket>`, `linkWhatsapp`) gives the number to the existing record today.
   - **The template buttons open a browser that does not know the player.** "Open match", "Enter the
     score" and "See the card" are URL buttons (`data/whatsapp-templates.json`). Since November 2025
     WhatsApp opens them in its own browser, which holds no Kicksmash cookie, so the player meets the
     match page as a stranger. The fix is a one-time sign-in link in the message text.
2. **LINE — built, waiting on an Official Account.** `src/lib/channels/line.ts` and
   `src/lib/line/`: the card in a group chat, the two taps, a signed webhook, and the two policies a
   platform that cannot edit a message forces — re-send only when something a player would notice
   changed, and answer on the free reply token rather than a metered push. Off until
   `LINE_CHANNEL_TOKEN` and `LINE_CHANNEL_SECRET` are set, which needs a LINE Official Account: the
   owner's to create, like WhatsApp's. **It ships in English** — decided 15 September. Thai waits
   until somebody is using it, because there is nothing to translate *for* yet.

   The numbers, since they were once given wrongly as one number (counted again on 25 September 2026,
   and the website's again on 15 October 2026: the leaves of `messages/en.json`).
   The card in a chat is its own set of **153 strings** in `src/lib/telegram/card.ts`, in three
   languages since 19 September 2026 (Spanish came with the inside of the bot, above); the coach's
   assistant has its own set, also in three. The **2,502** strings are the website, which has three.
   So Thai in a LINE chat is 153 strings and Thai on the website is 2,502, and neither of them is what
   stops LINE going live: the Official
   Account is.
3. **The serious tournament: run one for real.** All five steps are under Built. What is left is
   not code: an organiser (the Thai Padel Series, or Erik's next Open) runs a weekend on it, and what
   they trip on comes back here. Formerly listed here: the big-event extras — a stream link on a match or a
   court ("Watch live"; the organiser streams on YouTube or Twitch, we link), check-in by QR, a
   lucky loser, a results file, a ranking across editions.
4. **A court a person can hold.** The rows exist, a match names a court, a lesson names one, and the
   club's day shows which courts are busy — all under Built. What is left is the hold itself: a
   court held in somebody's name for a time, and the rule that says who may give it back and by
   when. No payment passes through Kicksmash. This one waits for the owner, because a hold is a
   promise to a person about a physical thing, and the cancellation rule is the club's policy rather
   than ours to invent.
5. **The full reel at the v8 standard: serve, best rallies, running score, statistics.** Written on
   29 November 2026 from the open-source research in `docs/research/padel-video-analysis.md`. The
   owner's order of 29 November 2026:
   - Every clip starts on the serve.
   - The rallies that the reel selects are long, very exciting, or funny with audible laughter or
     celebration. This is the baseline for the fast reel.
   - The full reel also gets a running score, match statistics and player statistics.
   - The only automatic input is the iPhone film (4K, 60 fps, behind the near back glass).
   - Other tools are for training and checks only: a second iPhone at the far corner of the court, the fence
     recorders, an Apple Watch, a racket sensor, a radar gun, hand labels and public datasets.
   - Taps on a phone or a watch during play are never an input.

   What is built: the sound finds the rallies. The Opus frame reader (`scripts/highlights/serve_reader.py`)
   moves the opening of each full-reel clip to the serve. Since 30 November 2026 it reads the 4K film at
   real pixels, up to 60 fps, through Roteo. On the 24 marked clips it found the serve time within
   0.05 s in 12 of 20 serves (the 1080p reader: 7), and it gave 14 right answers and 4 wrong ones (the
   1080p reader: 11 and 3). It costs $0.05–0.11 a clip, as Roteo bills it. A wrong answer takes the serve
   of another point or a later hit: that is the next fault to fix, and the serve finder's target.
   Tried on 30 November 2026 and dropped: the sound's hit times and a "last serve" rule in the reader's
   task (9 right, against 14), and a second short check of each answer (it removed 1 wrong answer and
   1 right one). The 24 marked clips hold at least two serves that the markers missed, found on real 4K
   pixels, and a third that is probably missed, so the 144 labels that the Mac confirms at 4K become
   the test set. The Mac's queue (issue 374): step 5 the point-end reader on the 44 confirmed points,
   step 6 the 144 serve labels at 4K, step 7 the first serve finder (train on one film, test on the other). `score_engine.py` decodes the games from the typed set
   scores. No open project has a decoder like it. No running score is shown yet.

   The limit: a correct score on screen needs the point winner right in about 98% of points. Today
   `winner.py` is right in 61%, and general video models are at chance (46–57% in tennis). So the
   games come first, and the point score comes last. The ranked steps, each measured on films that
   training did not use:
   1. **Serve spotter.** Fine-tune E2E-Spot (BSD-3) at 60 fps with RTMPose skeletons and the sound.
      Train it on about 1,800 serves from 10 films: the Opus reader pre-labels them, and a person
      confirms each one. Target: recall 98% and precision 99% within ±3 frames, on 300 or more serves.
      Then the fast reel and the full reel open on the serve. The reader cost leaves the $2 budget of a
      reel, and the score engine gets every serve and the side of every point.
   2. **Point list and fast-reel ranker.** A point is a serve plus a dead ball, and its length is the
      count of hits between them. A phone-only hit model and a reaction model learn from the fence
      recorders and an Apple Watch. A laugh counts only in the 0–6 s after the point, near the level
      of our own hits, and with a reaction in the picture. Target: 5 of 6 reel clips rated 3 or more
      of 5 by the owner or a builder, never by players.
   3. **Court, the four players and movement statistics.** A court-point model and smoothed foot
      tracks, with a second iPhone at the far corner as the truth. Target: feet within 30 cm on the
      near half and 60 cm on the far half, distance within 5%, no swap of identity in a match.
   4. **The far-end ball and how each point ended.** WASB or TrackNetV3 (MIT) at 60 fps, plus a
      classifier for net, out, glass, second bounce and winner. Target: ball F1 0.9 near and 0.8
      far, end type right in 90%. Measure the GPU cost against the $2 budget first.
      The detail comes from the 4K original, never from the proxy (the owner, 29 November 2026: at
      1080p the ball was too small to call in or out). The serve reader reads the 1920×1080, 30 fps
      proxy in sheets of 24 frames of 480 px; that is enough for a serve and far too little for a
      bounce. A detail check uses native-pixel crops of the 4K film at 60 fps around the bounce, the
      glass or the net: a few sharp images, each at most 2576 px on the long side (the API shrinks a
      larger one), at high JPEG quality, never the byte budget of `serve_reader.sheet_cap`.
   5. **Running score and match statistics.** A phone-only point-winner model, decoded by
      `score_engine.py`. Show the games when every game passes the margin gate. Show point scores
      only at 95% a point on held-out films, and a full point-by-point score only at 98%.
   6. **Hits and shot types for each player.** The sound gives the hit, the nearest player gives the
      hitter, and BST (MIT) gives the stroke of the near pair. Apple Watch labels are the truth.
   7. **Ball speed and the fastest shot.** A physics fit, checked against a radar gun. Show only
      near-side shots that are within 10% of the radar.
   8. **New cards and edits.** Player of the match, the longest point, distance run, time in no
      man's land, the quickest reaction, a bloopers clip, a clutch clip, 2x slow motion from 60 fps.
   9. **Player video technique analysis (future paid feature — Full Reel & 15-second Form Check).**
      Planned on 8 December 2026 after studying a single-camera gym form-check prototype (`@0xJeyx`,
      7 December 2026) that uses `MediaPipe Pose Landmarker Heavy` (33 landmarks plus full-body
      segmentation mask), OpenCV, NumPy and FFmpeg on CPU. Every angle, distance, timing and speed
      comes from deterministic per-frame pose math rather than model guesses, keeping per-clip cost
      to pennies. Target features for padel:
      - **Automatic shot-variant recognition before grading:** classify stroke variants (bandeja vs
        vibora vs flat smash vs kick smash, open vs closed stance, continental vs semi-western volley,
        underhand vs slice serve) and judge each shot against its own biomechanics norms so valid
        style is never flagged as an error.
      - **Proportion-matched ideal "ghost" overlay:** draw a white skeletal ghost matched to the
        player's own body proportions over slow-motion strokes (preparation, trophy/elbow-up overhead,
        split-step, contact point in front of the body, follow-through).
      - **Color-coded biomechanics video & telemetry sidebar:** render joint lines in teal (on
        target), amber (borderline) and magenta (fix), strobe the hand/racket path, show a live
        phase strip (`split-step | prep | contact | follow-through`), live angle/cm/velocity readouts,
        and a bottom chart recorder stamping every rep or shot across the clip.
      - **Real-unit calibration, fatigue drop & occlusion handling:** calibrate pixels to centimetres
        from player proportions (or `court.json` on match films), track peak wrist/swing speed drop
        across reps or sets (fatigue), use body-mask contours for trunk/back posture, and estimate
        cropped feet/ankles near the bottom of the frame.
      - **2-page shareable Technique Report:** Page 1 with 0–100 score gauges per shot/rep, KPI strip
        (shots analyzed, average score, recognized variant, errors + borderline count, speed + fatigue
        drop), verdict, transparent measurement notes, and **"Next session: 3 things"** (3 concrete
        numeric fixes). Page 2 with a **"What each shot showed"** metric-by-metric table and a
        **"What works"** table of passing checks against norms.
      - **Two entry doors:** (a) **Match-film breakdown** bundled into the paid Full Reel using each
        player's cleanest near-side 4K strokes; (b) **Standalone 15-second Form Check** where a player
        or coach films 3 to 5 practice reps from a side or back angle on any phone and gets the ghost
        video plus 2-page report in under a minute (also shareable inside the coach's book).
      - **Built & verified live on Modal CPU (8–9 December 2026):**
        deterministic biomechanics engine (`scripts/highlights/technique.py`, `31` checks in
        `tests/technique.test.ts` — MediaPipe 33 + COCO-17 adapter, calibration, cropped-foot estimation,
        visibility-gated 3-frame median wrist smoothing + `42 m/s` glitch cap, 8-variant recognition before
        grading, teal/amber/magenta checks, proportion-matched ghost, fatigue drop, 2-page HTML report),
        video overlay layout engine (`scripts/highlights/technique_overlay.py`, `24` checks in
        `tests/technique-overlay.test.ts`), match-film near-side COCO-17 bridge
        (`scripts/highlights/match_technique.py`, `14` checks in `tests/slowmo-matchtech.test.ts`), and
        Modal CPU Form-Check worker (`scripts/highlights/modal/formcheck.py`, Apache 2.0 `MediaPipe Pose
        Landmarker Heavy`, clip slice + crop support). Verified live on real 4K footage
        (`/vol/test/pointend/set3-clean4k.mp4`, 8 s `1920x1440` `59.94 fps` crop, `$0` API spend, `0 GB`
        Mac SSD): `smoke1` caught a `59.3 m/s` 1-frame MediaPipe jitter spike; after adding 3-frame median
        smoothing, `smoke2` (`/vol/test/formcheck/smoke2`) ran in **`38.57 s`** on Modal CPU, eliminated the
        spike (**`peak_speed_ms = 10.95 m/s`**, `slice_serve`, `average_score = 46.0`), and wrote
        `overlay.mp4` (`6.2 MiB`), `report.json`, and `report.html` (`3.3 KiB`).

   Licences: Ultralytics YOLO and every model trained with it are AGPL-3.0, so do not use them. The
   padel repositories `lmrt0572/padel-analysis` (AGPL-3.0) and Padex (GPL-3.0) are ideas only, never
   code. PadelVic is for research only. The Ghent hit-sound set needs a licence from its authors.
   PadelTracker100 (CC BY 4.0) needs attribution only. `MediaPipe Pose Landmarker Heavy` is
   Apache 2.0 (commercial use permitted).

   The owner's decisions of 29 November 2026:
   - The Anthropic API limit goes to $40 a month (option A).
   - The labels grow in rounds (option A). The reader pre-labels 300 serves, a session confirms them
     in the frames, and a first spotter is trained. The spotter then labels the rest, and the reader
     checks only the serves that the spotter is unsure of. The total is about $60–80, not $270.
   - The owner asks the players for a second iPhone on the side fence at three or four filmed matches
     (option A). Nothing in the app asks for it.
   - Where the second iPhone goes (29 November 2026): outside the far corner, where a side wall meets
     the far back wall, 2.5 m high (the highest place without a ladder), with the lens flat against
     the glass so that the glass gives no reflection. From
     there one 90-degree view holds the whole court, and the far half (the weak half of the film) is
     close. At the middle of the side fence, no lens holds both back corners of its own side, where
     the servers stand. Settings: 4K, 60 fps, the 0.5x lens, landscape, exposure and focus locked,
     a power bank, and 50 GB free. Start it before the warm-up.

   The films for training: the two whole 4K 60 fps films of 13 and 24 November 2026 give about 360
   serves, enough for round 1. The target is 10 films (about 1,800 serves), and two of them stay out
   of training for the test. Variety counts more than count: films from 3 or 4 courts, with one test
   film from a court that training never saw; other players beside the usual group; daylight and
   evening light. Keep the iPhone settings (4K, 60 fps) and the place behind the back glass. Type the
   set scores of every film in Kicksmash, for step 5. The 1080p 30 fps film helps the sound models
   only.

   Still open: an Apple Watch recorder for steps 2 and 6, which needs an Apple developer account.
   That decision comes after step 1.

   To redo at 4K (standing order 12; found on 29 November 2026). Most tests of who won a point read
   the 1080p proxy in frames of 480 px, so their verdicts are no evidence. In order:
   1. Who won the point on native 4K crops: set 3 of match 2, 44 points a player confirmed, against
      the same moments at 1080p (running on Roteo on 29 November 2026).
   2. If 4K lifts the winners well above the old 70%: the running score of that set again, the 4K
      reader into `score_engine.py`. Then step 5 moves up, before step 4.
   3. `winner.py` with poses at 10 frames a second, 6–8 s after the point, and the far feet from 4K.
   4. The serve tests with cheaper models (Haiku, Sonnet) on sharp 4K crops.
   5. Distance run and the fastest shot with the far feet from 4K (the far error is the proxy's).
   6. The shot counter with the 4K 60 fps ball (the ball is not invisible there).
   7. The ranking in `docs/research/padel-video-analysis.md`, which puts the point score last on
      the old 70–79%.

   The owner's decisions of 30 November 2026:
   - **No 1080p** unless a test proves that its result is as reliable as the 4K result (CLAUDE.md,
     standing order 12).
   - **Where the model calls run.** Production, and every test of production code: Roteo, because the
     reel job runs alone on rented Modal GPUs and needs an API. Development (fine-tuning, new methods,
     labels): Erik's Mac, through its GitHub issue. Anthropic: only the benchmark of item 6 (and the
     fallback when Roteo fails).
   - **Fast reels use the 4K serve reader too** (option A), until the trained serve finder replaces it:
     on the 6 marked fast-reel clips the openings on the serve went from 2 to 4, for about $0.45 a reel.
   - **Fix the building blocks before the 10 films are filmed.** The target is 95% or more, and a
     second iPhone with a low chance of success is not acceptable.

   The 4K winner tests of 29 November 2026 test nothing about 4K. Each point got 2 pictures, right in
   23 and 26 of 44 points at 4K against 23 and 24 at 1080p, which is coin-toss level. The full frames
   were shrunk to 2576 px, the most the API takes, so the model never saw the real 4K pixels. The
   19-frame run at Anthropic had the same fault and was cancelled. Real 4K detail reaches a model only
   as crops of the film that are not shrunk.

   **The point-end reader** (the next design for who won a point). A referee answers three questions,
   and the code, not the model, applies the padel rules:
   1. Who hit the ball last? The sound gives the time of the hit, the player's position the team.
   2. What did the ball touch first after that hit? The net, or the glass or fence before a bounce, or
      the floor outside the court: the last hitter loses. The floor inside the court: question 3.
   3. Did the other team return it before a second bounce? If not, the last hitter wins.
   Code finds the moments for free (the hits in the sound, the ball's last flight). The model gets one
   small 4K crop around the ball at each moment and one narrow question. The structure of the game
   (one server for each game, the serve side after each point) checks the answers. A close call at the
   far line can fall between two frames at 60 fps, so the target is 98% of the points decided and the
   rest marked "not sure", never 100%. The rules are code: `scripts/highlights/point_end.py`.
   The truth needs a look first: in 6 of the 44 confirmed points of set 3 (2, 3, 4, 15, 24 and 44), the
   note on how the point ended describes the other team winning. Either the winner or the note is wrong
   there; the 4K crops decide, and the owner confirms.

   **The building blocks, each with its own marked test set, all from the 4K film:**

   | Block | Target | Test set |
   |---|---|---|
   | 4K decoding and crops | a 90-minute film in an acceptable time and cost on Modal | measured |
   | Serve finder | 98% found, 99% correct, within ±3 frames | 25 marked serves, then 100+ |
   | Court lines | within a few pixels | marked 4K frames |
   | Far-end ball, 60 fps | found in 90% of frames near the end of a point | marked 4K frames |
   | Point-end reader | 98% of points decided, close calls "not sure" | 44 confirmed points of set 3, then more |
   | Score engine with the rules of the game | the set scores right | the scores typed in the app |

   The 10 films are filmed when the serve finder and the point-end reader pass their targets.

   Measured on 30 November 2026:
   - 4K decoding: `clean4k.mp4` decodes at three times real speed on 8 Modal CPUs, the far half cut out
     at real pixels too; a 90-minute film is about 30 CPU-minutes (about $0.20). The camera file itself
     (HEVC, HDR) needs 200 s for 60 s of film when every frame is turned to normal colour, so analysis
     reads `clean4k.mp4`, which the reel job makes once.
   - Court lines: at the far service line one 4K pixel is about 7 cm of court, at the near one under
     4 mm. A close serve at the far service line cannot be called from this camera at any resolution.
     The 1080p court fit is about 4 px (1.5 cm) off at the near service line at 4K. A refit on the 4K
     lines lowers that to 1.5 px but moves the camera to an unlikely height, so the court finder must
     run at 4K with its walls and band, not be patched.

   Measured on 2 December 2026, the serve finder in two steps (the Mac's stage 1, then the 4K reader):
   - Stage 1 (the Mac, `test/spot/candidates-<film>.json`, each film from the model that did not train
     on it): 663 and 697 candidates; 90% of the 255 confirmed serves lie within 1 s of one, 95% within
     2 s. Its score does not tell serves from the 443 checked non-serves (at 0.5 or more, one film keeps
     57 serves and 88 non-serves), so it only narrows the search.
   - The 4K reader on 4 s around a candidate (60 candidates, $4.75 on Roteo): on the film whose sheets
     were sound, all 15 non-serves "no serve", and 8 of 15 serves within 3 frames, 3 more within 0.5 s,
     3 missed because 4 s starts inside what looks like a running rally. On the other film the reader
     saw "false colour" in many sheets: the test turned each crop to normal colour after cutting it,
     which production never does (it reads `clean4k.mp4`). Not reproduced with the standard sheets or
     an odd-sized box; a 4K test reads `clean4k.mp4` from now on.
   - Cost: $0.079 and 68 s a candidate, about $54 a film. Too dear for every candidate, and not exact
     enough at the frame. What is missing is training data: three films give about 600 serves of the
     roughly 1,500 a trained model needs. The third film (four sets, a new court, the camera at about
     1.9 m) stays out of training as the whole-film test.
   - A Drive link to a 54 GB film answered "Quota exceeded" on the first download: Google limits the
     downloads of a large shared file in a day. The reel job's link path meets the same limit; upload
     in the app, or a fresh copy of the file, avoids it.
   - **"Choose from Google Drive"**, built 3 December 2026 (the owner: Drive, iCloud and Dropbox until Kicksmash has
     its own app; the sign-in only once the player asks for a full reel). The full reel's card opens Google's sign-in
     with the picker in it (scope `drive.file` only), and the reel host downloads the picked film as the player through
     the Drive API, so the daily limit for shared links does not apply. Dropbox and iCloud Drive links shipped on
     2 December. Hidden until the owner makes the Google OAuth client and puts its two values in Vercel.
   - The owner, 2 December 2026: the third film is not held out for ever. The serve finder is tested
     **leave-one-film-out**: train on two films, test on the third, and rotate, so every film adds training data
     and every test is still on a film training never saw. Step 8 on issue 374 gives the Mac match4.
   - **Work on Erik's Mac: free, and never at the Mac's risk** (the owner, 3 December 2026: "Happy for the mac to work
     on this as its free, just dont crash it"). Step 15 used about 90 GB of RAM and nearly crashed the system: many
     Claude helpers at once, each decoding full 4K frames (25 MB each). Every step given to the Mac carries these
     limits: at most 3 helpers at a time; ffmpeg cuts the crop and writes it straight to a PNG, never a full 4K frame
     held in memory; one point at a time for each helper; a memory check before each batch; 24 GB at most for all its
     work together; a bigger run is asked on issue 374 first, and each report gives the most memory used.
   - The point-end reader for production (`scripts/highlights/point_reader.py`, the Mac's recipe as one agent on
     Roteo) on the 44 points of match2 set 3, read from a clean4k copy of the set made with production's filter (the
     clock checked: a sound event at the last hit's exact time, and the serve where a person marked it). 8 right,
     2 wrong, 28 "not sure", 6 with no answer (Roteo's wallet ran out during the run: 402 "Insufficient balance"; the
     test had no fallback, the reel job has Anthropic). $5.97, $0.15 and about 1.8 minutes a point. Most points used
     all 12 sheets and ended "low": the agent spent its sheets looking for the end of the point. The Mac, with the same
     rules, placed its crops with the ball's flights and decided nearly every point. Next: the first sheets made
     ready (the end at 0.3 s steps, real-pixel crops around the last hitter), so the agent starts at the decision.
   - Version 2 (two ready sheets in the first message), 3 December 2026, the same 44 points on Roteo. The first runs
     were not fair: the code still sent everything to api.roteo.ai (4 MB) with a budget of 3.3 MB, so `prune` left the
     agent only its newest sheet; they gave 7 right, 5 wrong, 32 "not sure" ($6.69), and one try lost 43 of 44
     requests to 413 because `prune` did not count the ready sheets (it does now). On media.roteo.ai (32 MB; the
     roadmap said so from 30 November, the code did not until 3 December), nothing removed: **32 right, 8 wrong,
     4 "not sure"**: 40 of 44 points decided, 80% of them right (held out 31–44: 9 right, 3 wrong, 2 not sure).
     $2.91, $0.07 and a median 96 s a point; 40 answers "medium". The owner's target is 95%. Next: the far-end ball
     track as an input, and a look at the 8 wrong points.
   - **Far-end ball, first detector** (`scripts/highlights/ball_far.py`, 3 December 2026, numpy and scipy, CPU only):
     the ball in play is the thing that moves AND has the ball's measured colour (match2: the ball 236,253,126 and
     237,255,0; the lime court 181,218,102 to 190,236,128, so red ≥ 0.88 of green and green ≥ 235 separate them), as a
     dot or short streak, linked into a track that moves at least 3 px a frame. The first two colour tests found faces,
     knees and the court where a leg had moved; the measured one finds the ball at the racket and nothing else on the
     points looked at. It misses the ball high in front of the bright glass (motion blur mixes in the white). Real 4K
     pixels of the far crop (1792x640), every frame at 60 fps; about 6 s of CPU on 8 cores for 2.6 s of film.
   - **Its score** on the Mac's marked frames (issue 374, step 13: 20 points of match2 set 3, 1,034 frames at 20 a
     second, 710 with the moving ball inside the crop; real 4K pixels, PNG, no JPEG). Found = the detection within
     15 px of the mark; the clocks agree (frame offset 0 is best by far). Strict colour only: recall 44.6%, precision
     93.8%. In 355 of the 389 misses no spot passed: the real ball is often red/green 0.83–0.87 (the court 0.81–0.83),
     and blur over the glass raises the blue. Looser colour alone floods in false spots (precision 32–49%), with or
     without a test that drops spots beside a player. **Strict tracks followed through looser spots inside a search
     window: recall 70.8%, precision 93.1%** (`extend`). The target is 90%. A caution: 665 of the 724 marks were
     snapped to the centre of a yellow moving spot by the Mac's own tool, so the marks favour detectors of this kind.
   - Then, each tested leave-points-out (the 20 points in 5 groups; a group is scored by a model trained on the other
     15; `scripts/highlights/modal/ball_eval.py` reproduces every number): a trained check (gradient boosting on 13
     measures of each loose spot) adds approved loose spots as track starts: 77.0% / 94.1%. A second way in for a pale
     ball high in front of the white back wall, which fails every colour limit (point 1 lost a whole lob): a moving spot
     clearly more yellow than its neighbourhood, loose only: 80.3% / 94.1%. Gaps of up to 3 frames inside a track
     filled from the curve through its neighbours: **82.7% recall, 92.6% precision**. The first try of the contrast
     route also reached the strict spots and fell to 81% precision; re-running the scoring from the repository caught it.
     Still missed: the ball at the racket, at the net tape and mesh, slow near the top of a lob, and lobs above the
     crop (5 of the 20 points).
   - **The point reader with the ball track** (`ball_far.describe`, a text of the far-end ball 20 times a second from
     4 s before the end, in its first message; the detector without its trained check): 33 right, 9 wrong, 2 "not sure"
     of 44, $2.63. Without the track: 32, 8, 4. No real change: points flip between runs, and 7 are wrong in both. Two
     of those 7 disagree with the Mac's own 4K reading in step 13 (point 11 is not a point; in point 27 the far player
     catches the ball), so the key itself, rebuilt from serve labels and who served next, is not proven. Step 14 (issue
     374): the Mac checks the winner of each of the 44 points at 4K, the 7 disputed ones first, before the reader is
     tuned towards the owner's 95%.
   - **The checked answers** (step 14, `test/pointend/truth-44.json`: each point decided at 4K, lossless crops, nine
     helpers who did not see the key, then the Mac on every disagreement). Point 11 is not a point. On 4 points
     (23, 25, 27, 38) the players' accepted result differs from the rules as the 4K picture shows them: mostly a lob that
     bounces in near the far back glass and is caught (a floor bounce turns the ball's height down and up; at the far
     end 1 px is about 8 cm of depth). Scored by the rules, the reader without the ball track is **37 right, 2 wrong,
     4 not sure: 94.9% of the points it decides** (37 of 43 counting "not sure" as not right); with the track 38, 3, 2
     (92.7%). Scored by the players' call: 84.6% and 82.9%.
   - **The owner's decision (3 December 2026), option 3:** the score engine judges each point by the rules as the 4K
     picture shows them, keeps the players' typed set scores, and turns each point where the two differ into a
     "camera call" moment in the reel ("The 4K camera says this ball bounced in"). So the reader is scored by the rules;
     the truth files keep `played_as_winner` for the camera calls. The owner looks at points 23, 25, 27 and 38 by eye.
   - **Events in the ball track** (`ball_far.events`): a floor bounce is a V of the picture height (at least 5 px down to
     the lowest point and 5 px back up over the 3 found frames on each side), a bend a change of velocity of at least
     6 px a frame and 35% of the ball's speed. Checked against the Mac's four measured bounces: point 27 found at the
     exact frame (19 px in front of the glass foot; the Mac measured 23); 38, 22 and 23 not found, because the detector
     loses the ball where glass meets floor. `FAR_Y` for match2 was 70 px wrong (geo.py's 640; the floor starts at row
     about 712, measured by the Mac and here). The reader with the events: **35 right, 1 wrong, 7 not sure: 97.2% of
     the points it decides**, 81.4% of all 43 ($2.59). It is more careful, not more often right. One "not sure" was a
     Roteo 400 ("The request body could not be ...", cut at 120 characters; the readers now keep 600): not the size,
     since media.roteo.ai took bodies up to 31.6 MB in a probe.
   - **The owner's answers on 23, 25, 27, 38** (3 December 2026, from clips): A, B, A, B. Three follow the players'
     call ("out", a finger pointing up), one the rules. When the 4K picture cannot decide a call at the glass, the
     players' call decides; the truth is `owner_winner` where present (`test/pointend/truth-44.json`). Scored with
     these answers, the earlier runs fall to 85–89% of decided points. The brief now makes the players' call decide
     an unclear call at the glass (a finger up, a calm catch = out). First run with it: 23, 25, 27 right; on the 31 points
     that ran, 27 right, 1 wrong (28, a low-sure answer in the truth too), 3 not sure (96.4% of decided). 12 points
     failed on Roteo's 402: the wallet fell to about $3.90 (the $20 top-up went on about 9 test runs this day).
   - **The full run with the players'-call rule** (all 44 points after the top-up; $2.57, $0.058 a point, median 7
     sheets): **35 right, 2 wrong (6, 28), 6 not sure (3, 15, 25, 27, 33, 35): 94.6% of decided**, 81.4% of all 43.
     Points 25 and 27 were right in the first run and "not sure" in this one: on the hard points the reader varies from
     run to run. Most "not sure" points are a ball that leaves the picture at the near end or stops at the foot of the
     far glass; on point 3 the rally went on past the window. At $0.058 a point, a match of 150 points is about $8.70,
     over the $2 a reel: the reader can read only the points the free signals cannot decide.
   - **Memory of the ball detector** (pull request 418, 3 December 2026). On a window of 552 frames (1792x640) one
     process held 11.5 GB: `spots()` widened the whole window to int16, and `read()` held ffmpeg's bytes twice. Now
     1.9 GB, the window of crops alone, with identical spots. `ball_score_film.py` now says why each detection that is
     no hit counts against precision (`not_hits`), for the low zetn precision (74.5% recall, 73.9% precision, step 16).
   - **The owner's decisions of 4 December 2026.**
     - 94.6% of decided points is good enough for now. The roadmap keeps a path to 99%: the free signals first
       (the typed set scores, the server order, the side changes, a second serve after a fault, a serve
       repeated after a let, the players' reaction), then the reader on what they leave.
     - 100% is not possible from one iPhone at 0.5x behind the glass: reflections, and the near corners
       out of the picture.
     - The full v8 reel of the film of 3 December is made first on the Mac, with the Mac's own Claude and no
       API money (issue 374, step 19). The owner checks it against the v8 standard. Only then does the method
       move to Modal with Roteo.
   - **The owner's review of the first reels from the 4K keys (5 December 2026): neither meets the v8 standard.**
     The rules that follow from it:
     - **One clip, one point.** A clip starts at the serve that is played (not a first serve that is out) and ends
       after the winning shot and a short reaction, always before the next serve. On 3 December clips started with a
       fault, ran on after the point, or held two points.
     - **"Long rally" only for a long rally:** long in seconds (the key) and in shots (the hits heard between the
       played serve and the dead ball). A point that ends in its first few shots on an error is not included, unless it
       is special: a smash winner, a ball out of the court, a great retrieval, a funny moment.
     - **After each rally:** the shot of the rally in slow motion (a smash, the winner, an exceptional return; either end
       of the court), whenever it is captured properly; and a close look only when it shows a face with an emotion
       (a celebration, a laugh, a high five, frustration), never a back or a walk. The Mac's key says who reacts, how
       and when. A sound effect only where it matches the moment; none is better than a wrong one.
     - **4K:** a 4K master (3840x2160 and 2160x3840) and a 1080p copy for sharing (about 400 MB; WhatsApp takes 2 GB at
       most). The faces must be sharp on an iPhone: the opening faces and every close look come from the 4K original.
     - **The score:** a box with the set score only, where the score during play cannot be shown (the games inside a
       set rest on the winners of the points, which are not sure enough).
     - **The tall layout follows the ball** as well as the players, so a ball does not leave the picture.
     - **Sound:** an EDM track with deep bass; a deep fight-night announcer (not a copy of a real person's voice).
     - **Quality checks:** the owner gets the full-quality file, never a compressed preview. The full files go to the
       Mac's disk from the store.
   - **Who is who inside a pair** (5 December 2026). In the new reel of 3 December, two tracks held the same man and the
     other man had no track. The look (DINO) follows the side of the court more than the person: the near left and near
     right players were 15.6 apart in the look, the two men of the pair 11.9. The shirt colour kept them 2.1 apart, with
     a spread of 0.5. `who.py` now gives the look a weight of 0.1, not 0.3 (`LOOK_W`). On 3 and 4 December every clip
     then joins the right person. Without a key, the clips also group by pair and not by the light, which was the
     known fault of 4 December. `test_who_pairs.py` holds the measured sizes.
   - **The new reel of 3 December** (5 December 2026). Three more faults, found before the owner saw it:
     - **Titles:** the seconds came from the first and the last heard hit, and the phone hears about half of them. A
       point of 12.0 s by the key was called a "9-second rally". With a key, the title now takes the key's seconds
       (`key_title`).
     - **Cheers:** 14 points and 12 cheers. The list wrapped, `cheers.py` refused a cheer used twice, and the job
       stopped. Now each point gets its own cheer, and the shortest rallies get none (`cheer_of`).
     - **Opening portrait:** the chosen frame of one player had a glass reflection over the mouth. The face in the
       reel was broken, and every test of `portrait.py` passed it (mouth 1.0, skin 1.0): the reflection has the
       colour of skin. Frames a few seconds earlier were clean, sharp and twice as large (about 130 pixels in 4K).
       For this reel the frame was chosen by eye. **Next:** a test that finds a reflection over a face, or the
       player's profile photo when no frame of the film is clean.
     - **Portraits, two new rules** (6 December 2026, `portrait.py`). Of the eight portraits of the reels of 6 December,
       five were chosen by eye: a ball over the mouth, a ball at the chest, the mesh of the cage over a face, a lunge,
       a reflection. Now a ball in the part that the opening cuts counts against a frame (`ball_in_cut`: 0.39 and 0.23
       of the face's box in the two bad frames, 0.13 or less in twelve clean ones), and a small face loses much more
       (`SIZE_POW` 2.0, was 0.8: the soft and meshed faces were 40 to 60 pixels wide, each one chosen by eye 116 or
       more). Run again with no person: two of the five are right by themselves (a face of 125 pixels where it was
       56; the frame that was chosen by eye), one is better (the ball is beside the head, not over the mouth), and
       two are as before (the lunge; a face of 60 pixels behind the mesh, whose only large frames are in a stroke).
       **Still open:** the mesh and a reflection over a face have no test; the profile photo is the way out.
   - **The owner's review of 6 December 2026: the reels of 3 and 4 December are good enough for the fast reel.**
     Made from the Mac's 4K recheck (step 25): of 57 "long rallies" of the keys, 13 held two points and 2 held none.
     The reels hold the 8 best real rallies of each match, 1080p only (the 4K master added little), with the wall
     clock, the set box and the mark "https://kicksma.sh TV" with the app's logo. On the wide reel the mark and the
     clock are top left and the score box top right; on the tall reel they are one stack in the band above the picture.
     - **Slow looks:** only the shot the key names (the winner or the last save); a far player's winner gets a wider
       slow look, not a close one. **Sound:** no cheers with a key (almost every effect was wrong for its moment).
     - **A person still does two jobs** for these reels: the Mac's Claude finds the real serve and the real end of each
       rally, and rates the rallies. The fast reel in the app needs both from the job itself.
     - **A reel that plays shows on the match page to anybody with the link** (it did on the reel's own page only).
   - **Fast reel and full reel: what each is, and what each costs** (the owner, 6 December 2026).
     - **Fast reel: always free.** The quality above. And sending the whole film of a match must be much quicker and
       easier for the player than it is today: that is part of the fast reel, not an extra.
     - **Full reel:** the fast reel plus the score during play, the winner of each point, the match numbers and the
       fastest shot. Open for later, not decided: a price of about 99 baht for a full reel, once it fully delivers:
       99% of points right, advice to each team on how to improve its game, and an analysis of each player's
       technique (see step 9 above: shot-variant recognition, proportion-matched ghost overlay, color-coded
       biomechanics telemetry, fatigue tracking, and a 2-page shareable technique report, plus a standalone
       15-second Form Check add-on for practice and coaching). Until then nothing is charged.
   - **The narration of a point** (the owner's idea, 6 December 2026; the Mac's steps 28 to 30 on the film of
     4 December, typed scores 6-7, 3-6, 3-4). The reader does not say who won. It writes the serve, each shot, the
     last event and what the players do after it; the rules give the winner (`winner_by_rules`), apart from the
     winner that the reaction suggests.
     - **Result, set 1:** changed winners 13 of 95 to 8 of 94, weak games (margin under 0.5) 7 of 13 to 0, with the
       serve sides and without. **Set 3:** weak games 3 of 7 to 0 after a second look at the 12 ends "not seen"
       (8 became seen; 3 stay: the ball or the receiver is outside the picture). Set 2 had 0 changed before.
     - **What it found in the point list:** rows that are no points (a first serve that was a fault, a let), missed
       points, rows that hold two points, serve times that were the return. The first read of an end agreed with the
       second look for 4 of 15 points only: a narration needs the whole rally and the seconds after it.
     - **Limits:** one match; the set scores were typed; the Mac's Claude wrote the narration, not the reel job.
       A "changed winner" is a point the engine changed to fit the typed score, not a check against a true list.
     - **Its price as a model call** (10 points of that film, Opus through Roteo, 4K sheets, at most 20 sheets):
       $2.44, $0.24 and 2 to 4.5 minutes a point; a winner for 8 of 10, the same as the reference for 7 of those 8.
       A match of 190 points would cost about $46; the three-question point reader costs $0.07 a point ($13).
     - **The owner's decision (7 December 2026):** the limit of $2 for a reel stays. The Mac's Claude writes the
       narration, free, for the matches the owner chooses. The reel job makes no running score by itself until a
       reader exists that fits the limit.
     - **A reel with the games score** (4 December, made by hand from these results): the box shows sets and games.
       A row of the score file may carry `early`, for a clip that holds a second short point after the one that
       ended a game (`stamp.change_time`). Two of that reel's eight "best rallies" each hold two short points.
     - **A second film, 24 November** (steps 31 and 32; set 1, typed 6-3, 49 points): the narration does not prove
       the score there. First look: 22 winners by the rules, 26 ends "not seen", and the engine fitted one pair with
       1 changed winner and 0 weak games. Second look: 37 winners, 12 ends not seen, and the fit got worse (4 changed,
       2 weak games of 9 for one pair; 7 and 4 for the other). **Few read winners fit almost any typed score: a good
       engine line with under about three quarters of the winners read is no proof.** The cause is the camera: low,
       very wide and close behind the near glass. Of the 12 ends that stay unseen, 9 need a camera further back and
       higher (the near corners, the floor under the camera, the space above the court); a less wide lens alone
       makes it worse. The narration of one set also used up the week's limit of the owner's plan: it costs no API
       money, but it is not free.
     - **Option 2C and Step 33 benchmarks (7–8 December 2026):** the owner chose one-iPhone-only Option 2C (suction cup flat
       on the back glass at 2 to 2.5 m standing height, 4K 60 fps 0.5x zoom; extra microphones, clickers and second cameras
       parked for next year; selective narration kept in reserve only for unsure points and weak games; $2.00 full-reel
       budget cap unchanged).
       - **Part 1 (8 December 2026, merged from `mac/score-locks`):** added `END_SWAP` (odd-game end switches and mixed
         `near_pair` inside a regular game) and `SERVE_ROT` (best-fitting four-player server cycle) to
         `scripts/highlights/score_engine.py`, wired into CI via `tests/score-engine.test.ts` (`31` score-engine checks,
         `47` stats checks). Measured on `match6` and `match7`: surfaced 0 misfits on `match6` set 1, 2 end-swap misfits
         on `match6` set 3, and 2 end-swap plus 3 serve-rotation misfits on `match7` set 1. Proved that structural locks
         protect game boundaries and server order but leave 86.2% of points (`162 of 188`, about 138 to 155 points in a
         90-minute match) needing point-winner evidence when 0 winners are read.
       - **Part 2 (8 December 2026, complete on Modal + APIs, 0 GB on Mac SSD):** Mac worker 2 benchmarked
         6 candidate rows on `/vol/test/pointend/set3-clean4k.mp4` (`match2` set 3, `3840x2160` `59.94 fps`,
         unshrunk 4K crops via `scripts/highlights/modal/bench_pointend.py`, scored through `point_end.decide`
         on `test/pointend/truth-44.json`, 43 scored points + 1 non-point `n=11`; total study spend `$2.24`
         across Roteo `$1.896`, Modal L4 `$0.184`, and Gemini `$0.160`, each stage under its approved budget):
         - **Baseline `claude-opus-5-5`** (Roteo, multi-turn `point_reader.py`, 43 scored): `35 right, 2 wrong,
           6 not sure` (**94.6%** of decided, `$0.0580/pt`, `$2.55` total, `test/pointend/run-2026-12-02.json`).
         - `claude-sonnet-5-5` (Roteo `/v1/messages`, `point_reader.py`, 24 scored, stopped at `$1.30` cap):
           `10 right, 4 wrong, 10 not sure` (**71.4%** of decided, `97.56 s/pt`, `$0.05295/pt`, `$1.3237`,
           `step33-sonnet55.json`). **Eliminated** (same cost as Opus, slower and much weaker).
         - `gemini-3.5-flash-lite` (Google AI Studio, unshrunk 4K `1280x720` crop MP4 `fps=10` + audio +
           overview + knocks, 43 scored, 0 errors): `26 right, 17 wrong, 0 not sure` (**60.5%** of decided,
           `12.98 s/pt`, median `20,405 in / 105 out / 0 thoughts`, `$0.00203/pt`, `$0.0892`,
           `step33-gemini35flashlite.json`). **Eliminated standalone** (overconfident coin-flip).
         - `qwen3-vl-8b` (`Qwen/Qwen3-VL-8B-Instruct` Apache 2.0 on 1x Modal L4, `load_secs=11.85 s`,
           `max_pixels=2560x1440`, 43 scored, 0 errors): `25 right, 18 wrong, 0 not sure` (**58.1%** of
           decided, `17.13 s/pt`, median `6,910 in / 118 out`, `$0.00387/pt`, `$0.1701`,
           `step33-qwen3vl8b.json`). **Eliminated standalone** (overconfident coin-flip).
         - `qwen3.8-max` (Roteo `/v1/chat/completions`, 43 scored, 0 errors): `25 right, 18 wrong, 0 not sure`
           (**58.1%** of decided, `11.48 s/pt`, `$0.01271/pt`, `$0.5594` + `$0.0129` probe,
           `step33-qwen38max.json`). **Eliminated standalone** (overconfident coin-flip).
         - `gemini-4-hydrogen` (Google AI Studio, same 4K crop MP4 + audio, `max_output_tokens=8192` required
           for thinking tokens): `2 right, 1 wrong, 0 not sure` on `n=3` (+1 smoke, `~19.2 s/pt`, median
           `21,360 in / 94 out / 1,975 thoughts`, `~$0.0165/pt`, `$0.0663` total); **blocked by Google AI
           Studio free-tier 5 RPD `HTTP 429` quota** (paid billing tier is an owner decision).
         - `gemini-3.8-flash` (Google AI Studio, same 4K crop MP4 + audio, `max_output_tokens=8192`):
           initially `HTTP 503 UNAVAILABLE` on 8 December (`22:06–22:50 +07`); endpoint recovered on 9 December
           (`07:46 +07`, `pt 1` OK `20,396 in / 85 out / 770 thoughts`), then hit the **5 RPD free-tier `HTTP 429`
           quota** on `pt 5/44` (stopped immediately, `$0.0557` spent). Partial `n=4` completed: `1 right,
           2 wrong, 1 unsure` (**33.3%** of decided, `52.85 s/pt` median, `$0.01185/pt`).
         - **Step C offline consensus & portrait audit (9 December 2026, `$0` API spend, `modal/validate_modules.py`):**
           2-way and 3-way unanimous consensus of cheap models (`gemini-3.5-flash-lite`, `qwen3.8-max`, `qwen3-vl-8b`)
           is **definitively eliminated** — 3-way disagreed on `74.4%` of points (`9 right, 2 wrong, 32 disagreed`,
           projecting `$20.05/160 pts` with Opus fallback). On `40` real anonymized volume portraits under
           `/vol/test/`, `portrait_checks.py` flagged **`4` real glass reflections** (`36` clean, `0` false mesh
           flags).
         - **Owner decision (9 December 2026): Option A approved.** Single-pass cheap vision models (`58–61%`,
           `0` abstentions), cheap ensembles, and `claude-sonnet-5-5` (`71.4%`, `$0.053/pt`) are all eliminated.
           Only multi-turn active 4K `claude-opus-5-5` (`94.6%`, `$0.058/pt`) meets the accuracy bar today. The
           owner approved **Option A**: keep Option 2C's deterministic physics/geometry first pass + selective
           `claude-opus-5-5` escalation via Roteo on the ~10–15% unsure/weak points under the `$2.00` cap (no
           paid Google AI Studio tier upgrade).
         - **20 TB Google Ultra Drive archive storage (9 December 2026):** The owner's Google Ultra plan includes
           `20 TB` of Google Drive storage (~450 full 4K match films). Modal's free volume ceiling stays at `1 TiB`
           (`85%` warn threshold): `scripts/highlights/archive_plan.py` + `modal/option2c_job.py --mode archive-audit`
           audit Modal usage and generate verify-before-delete `rclone copy` + `rclone check` offload manifests to
           move completed raw 4K films (`> 7 days`) off Modal to `20 TB` Google Drive while protecting `assets/`,
           `courts/`, active `uploads/` (`< 7 days`), and live `reels/` (`< 30 days`).
         - **Option A, stage 2: the selective escalation is wired (9 December 2026).** `escalate_run.py` turns the
           plan of the first pass (`escalate-queue.json`) into jobs for the 4K point reader, runs them under a hard
           money stop and maps each answer to a row for `escalate.merge_escalations`.
           `modal/option2c_job.py --mode escalate` runs it on a match folder: the reads (4 at a time, `claude-opus-5-5`
           by Roteo, Anthropic as the fallback), the merge into `reader-points.json`, the score counted again by
           `score_engine.py` (the first count stays as `score-engine-pass1.json`), and `option2c-final.json` with
           `escalation-run.json`. Without `--write --paid` it is a dry run: the jobs and the most the run can cost.
           - **The money stop:** the plan's estimate is a mean (`$0.058` a point); one read can cost three times
             that. Before each batch the run needs `$0.20` for every read in it, and it stops at the first batch
             the money does not cover. A read with no winner still costs its money.
           - **Live Modal dry-runs (Step F & Step G, 9 December 2026):**
             - Step F (`--mode archive-audit` + `--mode plan`): Modal `/vol` is `387.53 GiB / 1024 GiB` (`37.8%`),
               with `5` oldest archive candidates (`51.94 GiB`, `32.8%` after offload); fixed `rally_rank.py`
               (`_hits_count`) for real `/vol` `points.json` list-typed `hits`.
             - Step G (`--mode escalate` dry-run on `/vol/test/option-a/match6-set1/`, `94` points, `13` games,
               `6-7` tie-break set): `sets: true`, `games: false`, `28` escalation candidates (`$1.624`, fits
               `$2.00`), and exposed `24/28` `no_near_pair` + `1/28` `no_dead_t` skips.
           - **End-to-end running-score pipeline under `$2.00` total budget (9 December 2026, API + Modal compute):**
             - **Zero-API Pass 1 (`pass1_extract.py` + `pass1_score.py` + `pass1_runner.py`):** extracts 4-player
               `server` (including bottom-edge cropped near servers via the visible near-net partner in
               `ident['pairs']`, unlocking `score_engine.py`'s free `SERVE_ROT` lock), `R`/`L` serve `side`,
               post-point movement (`away`, `partners`), ball physics fusion, break-based set splitting, measured
               `dead_t` backfill, and padel `END_SWAP` `near_pair` parity propagation across regular games + 6-point
               tie-break swaps (resolving Step G3's `24/28` `no_near_pair` skips without inventing values).
             - **Two-wave game-decider escalation (`escalate.plan_decider_wave` + `score_pipeline.py` +
               `modal/option2c_job.py --wave two_wave --compute 0.25`):** Wave 1 escalates ONLY the game-winning
               last point of each weak regular game (plus up to 3 points in weak tie-breaks) because one `0.95`
               4K Opus read (`$0.058`) adds `log(0.95/0.05) = 2.944 >= honest.GAME_SURE (2.94)` to `game_margin`
               in ONE call (4x–6x cheaper than escalating whole games). Verified on real 2-set `6-4 6-3`
               `score_engine.py` round-trips (`19` games, `95` points): proves `19/19` games for `<= $0.70` API
               on noisy Pass 1 (and `$1.044` even on 100% blind Pass 1 vs `$5.51` naive; `$1.29` total with Modal
               compute). Wave 2 runs selectively only if any game stays weak inside remaining `$2.00` total cap.
             - **Stage 3 scorebox & fastreel wiring (`score_bridge.py` + `stamp.match_score_row` + `scorebox.py` +
               `modal/fastreel.py` + `score_engine.py` A/B pair labels):** exact `O(n^3)` DP running point scores,
               honesty tiers (`none`/`sets`/`games`/`points`), fixes proxy-clip vs whole-film timestamp alignment
               in `scorebox.py`, snaps reel clip serves from `score-engine.json` (`~$0.45/reel` saved on
               `serve_reader.py`), and atomically writes `score-sets.json` for `finish_layout` -> `scorebox.py`.
             - **Live Modal runs & prototype reel (Steps H–O1 on `#374`, 9 December 2026):**
               - **Workflow Option A shipped & verified (`scripts/ci-scope.mjs`, `.github/workflows/ci.yml`, `AGENTS.md`):**
                 highlight-only PR CI dropped from 13+ min to `1 min 12 s – 1 min 44 s`, and Mac workers run zero-wait
                 ephemeral `modal run` checks directly off open PR branches while full PGlite + Postgres remains mandatory
                 on web/DB PRs and all pushes to `main`.
               - **Epidemic Sound soundtrack picked & deployed (`modal/epidemic.py`, `modal/serve.py`):** 6 `"EDM deep bass"`
                 10 s stream audition clips (`600` Free credits) let the owner pick **`Rebellious Way (Instrumental Version)`**
                 (`079b8952-5a29-3493-8daf-dbec6827d1a1`, Basixx, `125.0` BPM, drop `65.04 s`), fetched via `--force` into
                 `/vol/assets/trial/kicksmash-music-bounce.mp3` (`22,300` of `25,000` Free credits remaining).
               - **Stationary court consensus (`court_find.py` `_majority_consensus`):** fixed Match 6's `52 px` false
                 refusal (stationary phone `moved_px: 0.5`, Part 1 outlier vs Parts 2 & 3 at `13 px`); passed live on
                 Match 6 (`status: ok`, `confidence: 0.76`, `consensus_parts: [1, 2]`, `spread_px: 14.7`, `13/13` tests).
               - **Private prototype reel rendered on Modal (Step L3, `17:53 +07`):** `wide.mp4` (`143.01 s`),
                 `tall.mp4` (`143.01 s`), and public-safe match-sound `share.mp4` (`137.94 s`) published to `/vol/reels`
                 with `Rebellious Way` (`crowd: false`) and v8 clip/title guards live (`before: 5 -> after: 4`, `1` short
                 error filtered, `2` false titles downgraded). Also shipped `fastreel.seed_score_dir` mtime refresh and
                 `cached_serve_reads` (`match/serves-cache.json`) + `dead_t` fallback snapping so cached re-renders skip
                 `clips`/`follow`/`ball` and save `$0.22` in serve reads.
               - **Adaptive escalation & 60 fps `ball_far` results (Steps L2, M2, N2, O1):** restoring prompt-cache-safe
                 pruning (`sr.prune`), raising mismatch skip threshold (`0.95`), wiring 60 fps 4K `ball_far.describe`
                 (`ball_clean.far_crop_from_court`) + `12` sheets, and adding `--retry-unsure` lifted Match 6 Set 1 from
                 `6/13` to **`11/13` sure games** (`$1.11` in L2; `4/4` decided in M2 with `ball_far`), leaving only `idx 0`
                 and `idx 6` coupled. Step O1 (`$0` diagnostic) traced the remaining gap to two near-half second-bounce
                 misreads by `point_reader.py` (`864.55` in `idx 0` and `2011.2` in `idx 6`); extended `prepared_sheets`
                 to include `2.0 s` post-point player reaction and sharpened near-half bounce rules in `point_reader.py`.
                 Full-day spend on `/vol/test/option-a/match6-set1` reached `$1.64` API (`+ $0.25` compute = `$1.89` /
                 `$2.00` cap) on 9 December.
               - **Targeted `--only-ts`, unseen recovery, proven cumulative scores & running-score prototype reel (Steps P–S on `#374`, 9–10 December 2026):**
                 - **Owner `+$0.50` follow-up (Steps P2, Q1, Q2, R2; `$0.5027` API total):** shipped `--only-ts` single-wave
                   targeted override (`score_pipeline.py`, `option2c_job.py`), far-shot `net` verification (`point_reader.py`),
                   `recover_unseen_from_runs` + `--only-ts st:dt` + `--reserve` (`pass1_extract.py`), and `seed_serve_cache_from_points`
                   (`fastreel.py`). `2011.2` flipped cleanly to Team `0` (`0.85`), locking all 5 other Team-1 games `>= 4.57`,
                   and `idx 10` (`3028.95`, `$0.0273`, 3 sheets) lifted to `3.93` -> **`10/13` sure games** (`idx 7..12` all
                   sure). `864.55` returned Team `0` across four independent 4K reads (loose ball at net foot `y ≈ 900`), and
                   off-frame left-edge plays (`2047.8`, `1813.95`) returned honest `sure: "low"` (prompting a guard so
                   `allow_demote` only clears previously escalated rows, never first-pass rows).
                 - **Mathematically proven cumulative scores (owner decision, 10 December 2026; `honest.py`, `score_bridge.py`):**
                   added `proven_games` via prefix-or-suffix invariance per set (a sure game's cumulative score is mathematically
                   invariant iff every game before it is sure forward from `0-0` OR every game after it is sure backward from
                   the typed final score; weak and sandwiched games stay sets-only and the 6-tile `card` stays gated on full
                   `13/13`). On Match 6 Set 1 (`10/13` sure), `score-sets.json` proved `47/95` points with cumulative `games`
                   and `17` with live `points` (`idx 7..12`, including `c1` at `6-5 | 0-40 -> 6-6 | 0-0`).
                 - **Running-score `Rebellious Way` prototype reel published privately on Modal (Step S, `12:50 +07`):**
                   Step S1 (`$0.00` API, `23 s`) + Step S2 (`fastreel.py --dry`, `22m 19s` wall clock, `$0.13` serves for 2
                   newly included clips with 2 cached + 1 snapped, `0 GB` Mac SSD) produced `wide.mp4` (`192.76 s`),
                   `tall.mp4` (`192.76 s`), and public-safe match-sound `share.mp4` (`187.65 s`) with `score.shown: true`,
                   `score.tier: "points"`, `points_shown: 17`, `stripped: []`, `3` live `scorebox.py` PNG overlays on `c1`,
                   `Rebellious Way` (`125.0` BPM, drop `65.04 s`), and `v8_refine` (`5 -> 5`, `2` false titles downgraded).
                   Next wall-clock optimization noted: skip redundant `who.py` when `who.json` + `ident-m*.json` already match
                   so cached score-only re-renders skip `follow`/`openings` (`~22 min -> ~3 min`).
                 - **First 100% local Mac reel passes 6/6 visual QA with live tie-break & set-point finish (Steps T–V on `#374`, 10–11 December 2026):**
                   - Fixed all Step S and Step T visual QA regressions across `score_bridge.py`, `fast_points.py`, and
                     `modal/fastreel.py`: `select_scored_stretches` (strictly live-updating `before != after` clips, warm-up
                     exclusion, finale slot reserved), `has_placeholder_names` / `require_real_names` hard guard, `crowd: false`
                     respected in `choices_of`, numeric tie-break points + final `0-1 | 6-7 | 7-9` set-winning box in
                     `build_score_rows`, `who_cache_valid` + cached `openings` skip, and `engine_point_for_clip` + `set_point`
                     survival so short set-winning points (`2.03 s` at `3670.97..3673.0`) survive `fast_points.py` and
                     `refine_fastreel_points`. Fixed Modal `home()` missing `film.json` symlink discovered during Step V debug.
                   - **Owner standing decisions (11 December 2026):** (a) **Erik's Mac for all testing and fine-tuning; Modal for
                     production only** (or testing a fully automated pipeline already optimized and meeting all criteria;
                     `modal volume get` allowed to copy store files to the Mac); (b) keep at least **10 GB free on the Mac disk**
                     at all times; (c) local Mac sessions may edit highlight code (`scripts/highlights/**`) on `mac/<topic>`
                     branches with tests, while cloud opens PRs with squash auto-merge (only the owner merges/approves).
                   - **Step V local Mac result (`scripts/highlights/local_finish.py`, `1a054da`, `$0` API, `$0` Modal compute,
                     `9.2 min` wall, peak `6.9 GB` RAM, `>= 12.6 GB` free disk):** **6/6 visual QA PASS** on `sheet-tall.jpg`
                     and all `18` `reel-tall/score-*.png` boxes (`c0..c5` all kept, `c5` `set_point: true` titled `Set point`,
                     live boxes progressing `4-4 AD-40 -> 5-4 -> 6-5 -> TB 2-3, 2-4, 6-6, 7-6, 7-8 -> 0-1 | 6-7 | 7-9`, real
                     Match 6 names everywhere, `Rebellious Way` `125.0` BPM / drop `65.04 s`, zero `crowd` step, local
                     `wide.mp4` `143 MB` / `tall.mp4` `68 MB` / `share.mp4` `65 MB`). Added `ffmpeg` `drawtext` preflight
                     auto-detection (Homebrew `ffmpeg-full`) to `local_finish.py`.
                   - **Step W (`v4`, 11 December 2026, 100% local Mac, `$0` API, `$0` Modal, peak `10.5 GB` / `6.9 GB` RAM,
                     `>= 12.1 GB` free disk):** fixed clip end timing (bidirectional 4K `dead_t` anchor in `score_bridge.py` +
                     `fast_points.py`, moving Clip 1 `9.40 s -> 17.98 s` and Clip 4 `83.90 s -> 92.79 s`, `6/6` clips playing
                     past dead ball), opening portrait sharpness & framing (`portrait.py` edge-clip + `< 95 px` penalties,
                     `versus.py` horizontal post-bridging + clamped `x`, lifting faces `165/66/159/92 px -> 165/192/159/132 px`),
                     and added the animated end-of-reel `>90%`-accurate `Player stats` card (`cards.py`, `render.py`,
                     `reel_points.py` `card_foot` fix from `mac/stats-card-foot`; 5 verified stats sliding in `0.55 s` apart,
                     `2.0 s` pause, then final end card). Passed `6/6` local visual QA (`wide.mp4`/`tall.mp4` `185.95 s`,
                     `share.mp4` `180.98 s`).
                   - **Steps X–Y (`match2` 4-set `$0` validation & vote-only game-score gate, 11–12 December 2026, `$0` API,
                     `$0` Modal, `13.9 GB` free disk):** `mac/serve-detect` (`pass1_extract.py`, `serve_filter.py`,
                     `pass1_runner.py`) added far-serve detection and game-edge rest-time server smoothing, lifting `$0`
                     server accuracy across all 4 sets of `match2` from **`58/182` (`32%`) to `180/182` (`98.9%`)** so all
                     `4/4` sets fit their typed scores (`3-6`, `2-6`, `1-6`, `0-6`) at `$0`. Paired with the **`$0` vote-only
                     game-score gate** (`score_engine.py` verified `game_margin` with vote-only rows at neutral `0.5`,
                     `pass1_score.py` `source: 'pass1_votes'`, `honest.py` all-vote-only set guard, and `escalate.py`
                     `vote_only` priority + unconditional 4K override): Step Y passed across all 4 sets with **`0` wrong
                     sure games** vs v8 and `truth-44` (`1/9`, `1/8`, `1/7` forced set-final games sure; `6/6` on `0-6`
                     forced set; Set 1 games 1 and 8 no longer falsely marked sure).
                   - **Owner API provider decisions (12 December 2026, `15:40 +07`):**
                     - **Anthropic direct API is primary** for Claude models (`$40` free credits available); **Roteo
                       (`media.roteo.ai`) is fallback** (`serve_reader.providers()`, also forwarding optional
                       `ANTHROPIC_WORKSPACE_ID`).
                     - **Gemini API now has `$40` paid/credit balance** — do not use the 5 RPD free tier (useless).
                     - **Steps Z2–AA2 (`match2` Set 3 Anthropic direct + `$0` Opus confidence audit, 12 December 2026,
                       `$3.95` Anthropic, `$0` Modal):** Run 1 hit a 60-minute socket hang (losing `$1.05`); Run 2 read 8
                       points (`$2.89`, `$0.36/read`), scoring `5/6` (`83%`) decided accuracy (`0` wrong sure games).
                       Auditing `51` Opus reads showed `0/51` `high`, `13/16` (`81%`) `medium`, and all `3` wrong
                       `medium` reads admitted unseen contact. Fixed with `180 s` hard HTTP timeout, per-read `fsync`
                       JSONL checkpointing, provider-aware cost (`$0.36` Anthropic vs `$0.058` Roteo), and explicit
                       seen-contact `high`/`medium`/`low` prompt rules (`point_reader.py`, `escalate_run.py`,
                       `escalate.py`).
                     - **Step AA1 (`match2` Set 3 `gemini-4-hydrogen` benchmark, 12 December 2026, `$0.957` Gemini,
                       `$0` Modal):** evaluated `34/43` (`$0.028/pt`, `33 s` median, `0` 429s, `82%` decided accuracy,
                       `14/17` right); `15/34` (`44%`) returned empty JSON because thinking exhausted `8192` tokens,
                       and old `0.92` Gemini confidence produced `1` wrong sure game (Game 1). Fixed in
                       `gemini_point_reader.py` + `bench_pointend_helpers.py` (`thinkingBudget=4096`,
                       `maxOutputTokens=12288`, anti-hallucination net-rebound rule, calibrated `_SURE_CONF`
                       `0.78 / 0.72` + unconditional 4K merge override); Mac `$0` re-score confirmed wrong sure games
                       dropped `1 -> 0`.
                     - **Steps AB1–AB3 (`match2` Set 3 `gemini-4-hydrogen` re-test + Bayesian hybrid fusion, 13 December
                       2026, `$0.935` Gemini, `$0` Modal, `13.2 GB` free):** `43/43` completed with **`0/43` empty JSON**
                       (down from `44%`), `$0.022/pt`, `20 s` median, `81%` decided accuracy (`22/27`). Added
                       `escalate.combine_independent_reads` (Bayesian log-odds fusion across distinct model families +
                       dispute clearing + `admits_unseen_contact` + causal `first_touch` guards) and
                       `escalate.plan_hybrid_verify_wave`; fusing `43` Gemini + `8` saved Opus reads jumped sure games
                       from `1/7 -> 5/7` with **`0` wrong sure games**.
                     - **Steps AC1–AC3 (6 targeted Opus checks + local Mac inventory, 13 December 2026, `$2.08` Anthropic
                       direct, `$0` Modal):** Opus scored **`3/3` right, `0` wrong, `3` honest `low`** (`$0.35/read`).
                       Calibrated partial-agreement caps in `combine_independent_reads` (`0.95` clean, `0.92`
                       `touch_mismatch` alone, `0.90` `unseen_contact` alone, `0.78` when both trigger as on `n=4`).
                       Local Mac inventory confirmed the `4 Dec` match (`work/zetn`, `87.8 min`, `40.2 GB` full 4K) is
                       the reel target (`v5`) while `match2` (`182` point windows across Sets 1–4) is the multi-set
                       score proof. Owner approved up to `$20` Gemini + `$20` Anthropic (`12:30 +07`) to reach the best
                       possible local Mac reel.
                     - **Steps AD–AF (`match2` Sets 1–2 Gemini + Set 1 Opus + `v5` local Mac reel, 13 December 2026,
                       `$2.17` Gemini + `$3.66` Anthropic, `$0` Modal, `14.87 GB` free):** `gemini-4-hydrogen` completed
                       `102/102` points across Sets 1–2 (`145/145` valid JSON across Sets 1–3, `0` empty JSON, `$0.021/pt`,
                       `21 s/pt`), and `9` targeted Opus reads ran on Set 1 (`$0.41/read`, `0` errors), holding **`0` wrong
                       sure games across all 4 sets of `match2`** (`Set 1: 0`, `Set 2: 0`, `Set 3: 0`, `Set 4: 0`). Shipped
                       all `v5` visual & reliability upgrades (`versus.py` unclipped `NO_SCORE_SPOILER=1` `MATCH HIGHLIGHTS`
                       badge, spoiler-free tall footer in `reel_points.py`/`gfx.py`, `+20%` larger `1080×972` native-4K
                       tall stage in `render.py`/`tallfollow.py`, `>= 1.2 s` winner callout hold + 10-frame tag anti-flicker,
                       `Verified 90%+ accuracy` stats card, signal-safe temp cleanup in `local_finish.py`, and `kind: file`
                       mtime cache invalidation in `reel_points.py`). Built and verified **`v5`** locally on Erik's Mac
                       (`~/kicksmash-local/m6s1-v5/tall.mp4` `185.95 s`, `wide.mp4` `185.95 s`, `share.mp4` `180.98 s`,
                       peak `4.2 GB` tall / `6.2 GB` both); total Mac spend `$8.86`.
                     - **Steps AG1–AG5 (`v6` local Mac reel fixing all 7 owner watch findings, 13–14 December 2026, `$0` API,
                       `$0` Modal, `53.4 GB` free):** disabled pose-guessed post-point `reaction()` slow-mos by default
                       (`AUTO_REACT=1` opt-in in `fast_points.py`, dropping `4/4` false positives), capped tall replay zoom
                       at `1.35x` (`render.py`), moved Kicksmash logo to top left on tall (`scorebox.py`), fixed ball-first
                       panning when near players are spread wider than one crop (`tallfollow.py` + unweighted midpoint in
                       `render.py`), added balanced two-pair `Serve pts won %` + `hardest_shot` honesty gate +
                       `_ensure_img_to_court_H` auto-inversion + `rank_best_rallies` across all `96` Set-1 points
                       (`score_bridge.py`, identifying `26.9 s` at `4-3` and `21.8 s` at `2-3` for `v6b`), and made
                       `share.mp4` opt-in (`--make-share` in `local_finish.py`). Built and verified **`v6`**
                       (`~/kicksmash-local/m6s1-v6/tall.mp4` and `wide.mp4`, `157.46 s`, `0` reactions, `4` shot replays,
                       `62%` vs `74%` Serve pts won, `6.2 GB` peak RAM); owner reviewed locally on Mac (`tall v6`).
                     - **Steps AH1–AH5 (unseen 85.1-min 4K match `IMG_7788.MOV` end-to-end proof + `v7` fixes, 14 December 2026,
                       `$0` API, `$0` Modal, `107 GB` free after owner cleared `101 GB` of old films):**
                       - **Unseen court & player clustering (`$0`):** `court_find.py` auto-fit passed first try (`RMS 2.0 px`,
                         confidence `0.67`, far service line ratio `1.008`, camera `X=4.92 m, Y=-3.46 m, Z=2.11 m`, no phone
                         move); `ident.py` cleanly split pairs (`1.000` near / `0.998` far) and detected all `8` odd-game end
                         changes matching `6-3 4-5`; far players detected `20/20` at 1080p and `10/10` at 4K.
                       - **100% blind `18/18` game score fit (`$0` API):** diagnosed `rf-core.js` `DEFAULTS` (`0.42*p999`,
                         `minHits=4`) dropping quiet far serves (`68` rallies -> `144` via `sensitive3` `s=7.5, minHits=3` in
                         `film_plan.js --rallies`), added `filter_active_court_rallies` (drops empty-court set breaks), 4 s
                         pre-serve formation search, and exact 4-player serve-rotation + global odd-game `END_SWAP` DP
                         (`decode_set_games` in `pass1_extract.py` + `pass1_runner.py`). Blind `sensitive3` (`0` hints,
                         `0` API) fitted **`18/18` games (`6-3 4-5`, `72+72=144` pts)**, exact Set 1 cycle `[1,2,0,3]`, exact
                         Set 2 cycle `[2,1,3,0]`, and `3/3` owner server anchors (`672 / 1401 / 2993 s`); added unfinished-set
                         support (`_set_finished` in `score_engine.py`, `locks[1].set_finished == False`), dual-pass spoken
                         call lock (`score_calls.py`; `mlx_whisper` on Set 1 produced `0` verified calls due to filler,
                         parked), multi-set highlight coverage (`select_scored_stretches`), and decider-first Opus planning
                         (`plan_hybrid_verify_wave` on 5+ point weak games in `escalate.py`).
                       - **`v7` watch fixes shipped (`tallfollow.py`, `render.py`, `score_bridge.py`):** broadcast ball-first
                         panning with `1.2 s` gap bridging, `MARGIN=260`, motion-weighted `active_player_x` (zero height
                         bias), and no-ball far-court safety clamp (`center +-200 px`); `4 Hz` (`0.25 s`) track binning +
                         real `court-find.json` `checks.rms` (`_bin_track_samples`, `_court_rmse_m`) fixing the
                         `0.036 + 0.100 = 0.136` 30-fps jitter-cap block.
                     - **Steps AH6–AH7 + owner decision `"Best-of stats only"` (14 December 2026, `$0` API, `$0` Modal,
                       `106 GB` free on Mac):**
                       - **4 December match (`m6s1-v7`):** `112–134 s` far-court panning drift **FIXED** (whole far court
                         and both far players kept in frame); **4/4 players passed `<= 10%` movement honesty gate**
                         (`0.089, 0.098, 0.062, 0.066` with real `checks.rms: 1.25 px -> 0.06 m`).
                       - **Unseen 14 December match (`IMG_7788.MOV`, `6-3 4-5`):** `track.py` + `ball.py` + `balllink.py`
                         worked first try on 6 multi-set clips with zero changes (`34%–53%` ball frames across all 6 clips),
                         and **4/4 unseen players passed the `<= 10%` movement gate** at `4 Hz` with real
                         `checks.rms: 2.0 px -> 0.09 m` (`0.049, 0.055, 0.063, 0.068`).
                       - **Root-cause `END_SWAP` DP fix (`pass1_extract.py`):** Step AH7b-1 revealed `end_swap_misfits`
                         stayed `4 + 4` because `pass1_score.py` emits `near_pair` as `'A'`/`'B'` strings while
                         `decode_set_games` checked `in (0, 1)`. `_near_pair_int` now normalizes both `0`/`1` and
                         `'A'`/`'B'`, activating the global odd-game end-swap lock and `obs_end` alignment on real runs.
                         `select_scored_stretches` also demotes accidental `> 38 s` merged audio spans below clean
                         single-point rallies.
                       - **Owner decision (14 December 2026, 17:12 +07): `"Best-of stats only"` on the end stats card.**
                         Each player tile shows ONLY a verified positive category winner (`Hardest shot`, `Top court sprint`
                         `>= 14 km/h`, `Most ground covered` `>= 25 m`, `Time at the net` only when high `>= 25%`,
                         `Back-court anchor` `>= 40%`, `Mid-court control` `>= 40%`, `Best server` `>= 50%`,
                         `Longest rallies`, `Longest rally served`, `Most serve points`). No `"Calmest pace"`, no
                         `"Least ground covered"`, no `"Toughest serve"`, no `"Quickest points"`, and no weak/low
                         percentage shown as a stat. Remaining slots up to 6 go to verified pair/match stats
                         (`Longest rally`, `Tie-break finish`, `Serve pts won`, `Average rally`).
                       - **Steps AH8–AH10 (4-film `$0` generalization proof, 14 December 2026, `$0` API, `$0` Modal,
                         `106 GB` free on Mac):**
                         - **`m6s1-v7` (4 Dec) A+ best-of-only stats card verified by eye:** `23.0 km/h Top court sprint`,
                           `60m Most ground covered`, `27s Longest rally`, `9-7 Tie-break finish`, `74% Serve pts won`,
                           `62% Serve pts won` — meets every v8 criterion and the owner's 17:12 rule locally on the Mac.
                         - **Zero-hint auto-warmup (`detect_match_start`) verified `4/4` across full 85–119 min films:**
                           `1 Dec` (`193` rallies -> `0.0`), `3 Dec` (`136` rallies -> `0.0`), `4 Dec` (`195` rallies ->
                           `0.0`), and unseen `14 Dec` `IMG_7788.MOV` (`159` rallies -> `692.28 s`, `16` warm-up rallies
                           dropped, exact first rally of Game 1 with or without `ident`).
                         - **Unseen `IMG_7788.MOV` zero-hint `END_SWAP` fit:** Set 1 dropped `4 -> 0` misfits (`0.0` cost),
                           Set 2 dropped `4 -> 2` (`6.0`); trace showed Set 2 Games 2–9 are `100%` pure and the `mixed_in_game`
                           misfit came from one stray break hit-around at `2876.1 s` (`226 s` after Set 1, `97 s` before Set 2),
                           now dropped automatically by `filter_isolated_break_rallies` (`>= 90 s` isolation both sides).
                         - **Honest court-fit scope (`court_find.py`):** `2/2` (`100%`) on films following `/film`'s centred
                           back-glass placement (`4 Dec` `0.76`, `14 Dec` `0.67`); `0/2` on older pre-guide corner / off-centre
                           ultra-wide films (`1 Dec`, `3 Dec`, both honestly reported `not_sure`, never faking numbers).
                         - **Step AH11 (`$0` API, `$0` Modal, `106 GB` free):** `filter_isolated_break_rallies` dropped the
                           `2876.1 s` break hit-around cleanly (`dropped_isolated_break = 1`, Set 2 opens at `2985.28 s`),
                           giving **`0` mixed games across all `18/18` games** (`0` misfits in Set 1; only `1` soft
                           `same_end_after_odd` after Set 2 Game 1, confirmed by `ident.json` vision as a real skipped
                           changeover after the set break — now ignored by `plan_hybrid_verify_wave` once Set 2 Game 1 is
                           sure so zero paid verification reads are wasted). `m6s1-v7` `wide.mp4` (`158.02 s`) refreshed and
                           verified by eye with the same 6 best-of-only tiles as `tall.mp4` (both layouts now meet every
                           v8 criterion locally on Mac).
                         - **Step AH12 (paid unseen `IMG_7788.MOV` 4K scoring, 14 December 2026, `$6.91` = `$3.757` Gemini +
                           `$3.153` Opus; `$15.77 / $20` used, `$4.23` left, `$0` Modal, `104 GB` free):**
                           - **Crop breakthrough:** mid-run test caught `1280×720` clipping near-court endings (`10/17` unsure);
                             switching to unshrunk `2560×1440` real 4K pixels (`court_crop_4k`, far glass to near baseline)
                             recovered `3/10` unsure points at the **same** per-frame Gemini cost (`$0.018–0.037/pt`).
                           - **Measured first-sweep results:** `74/143` Gemini decided (`69` unsure), `7/9` Opus decided ->
                             `3/18` games sure (Set 1 G3 `3.77`, Set 1 G9 forced, Set 2 G1 `3.91`), with **Set 2 Games 2–9
                             already at `1.41–2.68` vs `GAME_SURE = 2.94`**. Honesty gate refused to render until proven.
                           - **#1 root cause fixed at `$0`:** `sensitive3`'s `endPause=4.5` glued post-point ball-pickup taps
                             `4–15 s` onto `dead_t` (so clips missed the winning shot). Added `trimTrailingHits` in
                             `film_plan.js` and `trim_dead_t_from_hits` in `pass1_extract.py` (strips post-point taps while
                             preserving real mid-rally high lobs) plus `court_crop_4k` (`2560×1440`) in `bench_pointend_helpers.py`.
                         - **Steps AH13–AH15a (`$0` API, `$0` Modal, `104 GB` free):** `film_plan.js` `trimTrailingHits`
                           verified by eye (`1053.4 s` vs real `~1050 s`), pulling `51/143` points (`30/69` Gemini unsure)
                           earlier by median `9.1 s`. Added quadratic long-game penalty (`-0.35 * (L - 12)^2`) + calibrated
                           min-4 penalty (`-10.0`) in `decode_set_games` and raw-end warm-up cadence guard (`max(serve_t,
                           dead_t, end)` + `>= 40 s` break skip) in `detect_match_start`. Zero-hint blind rebuild on
                           `rallies-s3-new.json` (with AH12 paid caches re-merged) confirmed: `start_t = 692.28 s`,
                           **`0/18` mixed games**, every game `>= 4` pts, Set 1 odd-game swaps exact, Set 2 borders
                           `3 -> 4` & `7 -> 8` locked by `B -> A` end changes, and `3/18` sure games restored with Set 2
                           Games 2–9 at `1.41–2.68`.
                         - **Steps AH15b–AH15c (`$2.235` spend -> `$18.00 / $20.00`, `$2.00` unused, `98 GB` free):**
                           Set 2 trimmed-`dead_t` Gemini re-sweep (`4/15` decided, `$0.289`) + Set 1/Set 2 re-sweep (`3/19`
                           decided, `$0.432`) + Opus waves (`$1.514`) uncovered two key root causes:
                           1. **Confirming a non-decider loser point lowers margin** (`t=3451.2`, Set 2 G3 `1.88 -> 0.94`),
                              and `$0` counterfactual simulation proved confirming an already-decided Gemini `high`/`medium`
                              point on a `5+` point game adds `+0` sure games while flipping an `unsure` point adds `+1`.
                              Fixed in `escalate.plan_hybrid_verify_wave` (skips loser non-deciders, puts `unsure` points
                              strictly ahead of already-decided points on `5+` point games).
                           2. **Pass-1 `sensitive3` leaked false non-points:** Opus + eye check caught 4 non-points (`1587.7`
                              stretching/walking, `2649.7` end-of-set-1 net racket-tap handshake, `3840.4` empty court with
                              nearby-court audio, `5070.2` post-match net chat). Dropping the 4 false points lifted sure
                              games `3 -> 4 / 18` (`level: points`, `8` proven points, `6-3 4-5` fit), leaving 4 Set 2
                              stretches (`~83 s`) — below the `>= 6` multi-set stretch bar, so Mac paused cleanly per
                              Order 10. Fixed at the root in `pass1_extract.filter_active_court_rallies` (`$0` both-halves
                              occupancy + `>= 25%` active core frames + `>= 75%` net-huddle/handshake filter), plus
                              structured `last="none"` / `touch="no_play"` in `point_reader.py`, `bench_pointend_helpers.py`,
                              `gemini_point_reader.py`, `escalate_run.py`, and verified `no_play` dropping in
                              `escalate.combine_independent_reads` / `merge_escalations` (`1` Claude `no_play` OR `2`
                              distinct providers; never `1` Gemini alone, which broke Set 2).
                         - **Steps AH16–AH17 (`$0` API, zero Modal, spend stays `$18.00 / $20.00`, `98 GB` free):**
                           Real-footage validation on `IMG_7788.MOV` proved outdoor far-glass glare hides far players in
                           `ident.json` (requiring both halves dropped 22 real points and reset `start_t = 0.0`). Reordered
                           `detect_match_start` ahead of `filter_active_court_rallies` in `pass1_runner.py`, made empty-court
                           filtering glare-safe, fixed unfinished-set score-box sets increment in `score_bridge.build_score_rows`
                           (keeps `6-3 4-5` at `sets=[1, 0]`), and adopted the zero-false-drop tail-60% net-huddle rule
                           (`0` `back` players + `near`/`far` at `net` in `>= 50%` of tail active frames -> drops `5070.2`
                           at `$0`). Result on `138` points: `start_t = 692.28 s`, `4/18` sure games (`6-3 4-5` fit, Set 1
                           margins `1.27, 2.21, 2.82, 3.80 ✓, 0.64, 0.32, 0.32, 1.27, forced ✓`; Set 2 `4.71 ✓, 1.73, 0.94,
                           1.73, 2.21, 1.27, 0.94, 2.21, 3.48 ✓`).
                         - **Step AH18 (`$0` API, zero Modal, spend stays `$18.00 / $20.00`, `98 GB` free):**
                           `filter_active_court_rallies` dropped `5070.2 s` cleanly (`dropped_net_huddle: 1`, `0` false drops,
                           `137` points). Coupled Set 1 simulation showed `G5` (`0.64`) and `G7` (`0.32`) have `0` unsure points
                           (Gemini called points against the game winner), and dropping `2649.7` left an `unseen` point at the
                           end of Set 1 `G9`. Crucially, EVERY weak bottleneck game in both sets (`Set 1 G6/G7`, `G8/G9`;
                           `Set 2 G2/G3`, `G6/G7`, `G8/G9`) sits on a **same-end game pair** with no `END_SWAP` boundary
                           between them, decoded by pass 1 BEFORE non-points were removed or Gemini winners existed.
                         - **Step AH19 (`$0` API, zero Modal, spend stays `$18.00 / $20.00`, `98 GB` free):**
                           1. `rally_motion.py` across all `138` rallies proved **`near_p80 < 0.0035`** separates false
                              non-points cleanly with **`0/80` false drops** on real decided rallies (`min = 0.00559`):
                              automatically drops `2649.7` (end-of-set-1 racket taps, `0.00038`), `3840.4` (empty court,
                              `0.00000`), `5070.2` (post-match chat, `0.00008`), plus `1183.8` & `4027.1` at `$0` API!
                           2. The 18-game audit exposed why Set 1 `G8/G9` (`14+16` pts, `1` unseen) and Set 2
                              `G2/G3`, `G4/G5`, `G8/G9` were broken: `decode_set_games` sliced right through short
                              `5.3–14.2 s` intra-game gaps on same-end pairs (real changeovers are `18–88 s`), and
                              blindly re-running DP without point reads picked a split readers agreed with less (`4 -> 3`
                              sure). Fixed in `rally_motion.filter_motion_rallies` (`min_near_p80=0.0035`, wired into
                              `pass1_runner.py` for optional `motion.json`) and `pass1_extract.refine_boundaries_with_reads`
                              (penalizes `< 15 s` same-end borders + symmetric padel game-validity excess log-likelihood).
                         - **Step AH20 (`$0` API, zero Modal, spend stays `$18.00 / $20.00`, `98 GB` free):**
                           `pass1_runner.py` with `motion.json` automatically dropped `2649.7`, `3840.4`, `5070.2`,
                           `1183.8`, `4027.1` at `$0`, plus `1` real point (`4858.7`: `near_p80=0.00559` passed, but old
                           `court_p80 < 0.010` dropped it due to early `dead_t` trim; tightened `min_court_p80=0.002` /
                           `min_court_max=0.004` -> `0/80` false drops). Set 1 `G8 + G9` still sits at `12 + 18 = 30` pts
                           (`1` unseen, `10.3 s` border) — likely because `-0.35 * (L - 12)^2` forces a mid-block split
                           AND/OR the `29`-point block `[2200..2645 s]` hides extra non-points or a skipped end swap.
                         - **Step AH21 (`$0` API, zero Modal, spend stays `$18.00 / $20.00`, `98 GB` free):**
                           1. `filter_motion_rallies` kept `4858.7` (**`0/80` false drops**, `4` motion drops: `2649.7`,
                              `3840.4`, `1183.8`, `4027.1` + `5070.2` via net huddle).
                           2. Ground-truth 1-fps near-half eye check across Set 1 `1999.3–2644.8 s` cracked the entire DP
                              mystery: the `29`-point end-`A` block actually contains **THREE alternating serve blocks**
                              (`1999.3–2221.6` **near serve**, `2236.5–2473.8` **far serve**, `37.1 s` changeover gap,
                              `2516.5–2638.0` **near serve** ending on the **TRUE set point `2637.97–2644.81 s`**, Gemini
                              `A 0.78`) — proving players skipped a social changeover, which `decode_set_games`'s rigid
                              global `exp_np` schedule (`-6.0/pt`) could not tolerate! Fixed at `$0` by adding glare-proof
                              near-half-only `near_pose_end` (`'near'`/`'far'`) in `extract_serve_candidates` and scoring
                              serving-team alternation (`+3.0 / -4.5` per point) with soft local `END_SWAP` (allowing
                              skipped social changeovers while keeping `-6.0` no-mid-game-flip) in `decode_set_games`.
                         - **Step AH22 (`$0` API, zero Modal, spend stays `$18.00 / $20.00`, `98 GB` free):**
                           `near_pose_end` + local-swap DP **locked Set 1 `G9 = 2516.5–2638.0` (`7` pts, `0` unseen)**
                           and unlocked our **first clean Set 1 stretch (`[2634.5–2650.3]`, true set point `2637.97`)**,
                           lifting `sure_games` to **`5/18`** (Set 2 `G2=5.06 ✓`, `G6=3.80 ✓`, `G7=3.48 ✓`) and cutting
                           `unseen` `8 -> 6`. However, `near_pose_end` was skewed `68 near` vs `12 far` because single-box
                           flickers (`len == 1`) and post-return net rushes (`st .. st+0.5`) fired `'near'` on far serves
                           (merging Set 2 G1 `4 -> 8` pts). Fixed symmetrically in `extract_serve_candidates` (require
                           `len(near_items) >= 2`, strict `1 net + 1 back` vs `0 net + 2 back/mid`, pre-serve window
                           `[st - 3.5, st - 0.2]`).
                         - **Step AH23 (`$0` API, zero Modal, spend stays `$18.00 / $20.00`, `98 GB` free):**
                           1. `near_pose_end` was still skewed `51 near / 15 far / 67 none` because on far serves one near
                              receiver often stands at the side glass (cropped, leaving `len == 1, n_net == 0, n_back == 1`).
                           2. Full 9-game Set 2 near-half eye check (AH23c) proved ground truth: Set 2 follows exact
                              alternating serves (`B, A, B, A, B, A, B, A, B`), skips ONLY the G1->G2 changeover, and swaps
                              ends at `3480->3546` (after G3), `3794->4066` (drinks break 1, after G5), and `4408->4671`
                              (drinks break 2, after G7); `G5` has `3` seen rallies (`3761.9–3793.8`) and `G8->G9` is at
                              `4896.7->4920.9` (`24.2 s` gap). The DP had merged `G4(9)+G5(3)` into `G4(12)` and shifted
                              the `260 s` end swap onto even boundary `G4->G5` because `L=3` cost `-10.0` while an even-game
                              end swap only cost `-1.5`! Fixed in `pass1_extract.py`: cropped-receiver far-serve detection
                              (`n_net == 0 and n_back >= 1`), strict `-6.0` even-game end-swap penalty (keeping soft `-1.5`
                              only for skipped odd swaps), and calibrated `-6.5` `L=3` penalty.
                         - **Step AH24 (`$0` API, zero Modal, spend stays `$18.00 / $20.00`, `98 GB` free):**
                           1. `near_pose_end` is now completely balanced (**`far 50, near 44, none 39`**, skew eliminated!).
                           2. Best blind multi-set result so far (`refined 1.0`): **`5/18` sure games**, **`4` clean
                              multi-set stretches (`1` Set 1 + `3` Set 2)**: `[2634.5–2650.3]` (Set 1 set point),
                              `[2981.8–3007.0]`, `[3155.4–3175.5]`, `[5054.1–5071.0]`. Added `ensure_scorable_boundaries`
                              so dropping a `no_play` point from a 3-point game never leaves an unscorable 2-point game.
                           3. With eye-checked Set 2 borders (AH24b, zero manual winners): **`5` clean multi-set stretches
                              (`1` Set 1 + `4` Set 2)** — and Set 2 `G2` (`5/0/0`) is **`2.85` (only `0.09` below `2.94`!)**
                              between sure `G1 (3.80 ✓)` and `G3 (3.46 ✓)` (lifted the instant Set 2 `G7 (0.32)` moves
                              `+0.10`, unlocking `G1+G2+G3` prefix -> `7–8` stretches!). Set 1 `G8` still held `22` pts
                              because shifted social end-swap parity hit `-6.0` on even borders (relaxed to `+1.0` when
                              `has_pose_signal` is True while preserving `+5.0` odd preference and `-6.0` mid-game flip).
                         - **Step AH25 (`$0` API, zero Modal, spend stays `$18.00 / $20.00`):**
                           1. `ensure_scorable_boundaries` repaired Set 1 cleanly (`repaired = True`, `5/18` sure, `4` blind
                              multi-set stretches).
                           2. **Set 1 blind DP is 9/9 (100% exact):** 4-frame near-half eye check of all 60 Set 1 `G1–G8`
                              rallies confirmed every single Set 1 game border matches the blind DP point-for-point
                              (including the real `22`-point deuce `G8` and repaired `3`-point `G5`).
                           3. **100-run `$0` surgical simulation (AH25c-2):** on exact borders (`5` stretches at `$18.00`),
                              **1 single 4K read (`3698.1`, Set 2 `G4`, `21.8 s`, fused reader already `B 0.668`, `~$0.15`)**
                              flips Set 2 `G2` (`2.85 -> 4.26 ✓`) and `G6` (`1.59 -> 2.99 ✓`) -> **`7/18` sure games, `10`
                              `points`-level games, `6` clean multi-set stretches (`1` Set 1 + `5` Set 2)**.
                         - **Step AH26 (`$0` API, zero Modal, spend stays `$18.00 / $20.00`):**
                           1. 98-run 2nd-read simulation (AH26b) confirmed no 2nd read adds a 7th stretch (`3698.1` alone
                              at `~$0.15` is the optimal surgical read inside the `$2.00` remaining).
                           2. Set 2 `G4–G9` rally table exposed why blind Set 2 DP missed `G5/G6` (`4066.1`, `259.1 s` drinks
                              break + end change `A -> B` swallowed into `3`-pt `G5` because `int_flips = -6.0 < L=3 -6.5`
                              and 3-pt majority let `4080.2` steal the `+5.0` swap bonus) and double-counted noisy glare
                              `side` inside `_game_excess_cost`. Fixed universally in `decode_set_games` (`int_flips = -14.0`,
                              `>= 90 s` drinks-break internal guard `-14.0` + `+2.0` border bonus, exact adjacent `near_pair`
                              border swap check, `side_pen=0.0` inside `read_excess_cache`, calibrated `near_pose_end`
                              `+2.2 / -2.8`).
                         - **Steps AH27–AH29b (`$0.30` single 4K read on `3698.1`, total `$18.30 / $20.00`, zero Modal, `87 GB` free):**
                           1. **100% blind multi-set breakthrough on unseen `IMG_7788.MOV` (`6-3 4-5`):** Set 1 blind DP stayed
                              `9/9` (100% exact), Set 2 drinks break (`4066.1`) fixed, and the single owner-approved 4K read
                              on `3698.1` (`$0.30`, `A` at `0.85`) unlocked **`6/18` sure games, `10` points shown, tier
                              `points`, `6` clean multi-set stretches (`1` Set 1 + `5` Set 2)** on the **100% blind refined
                              split (zero manual borders, zero manual winners!)**.
                           2. **First full local v8 reels rendered (`wide.mp4` + `tall.mp4`, `141.9 s` each, `Rebellious Way`
                              `kicksmash-music-bounce.mp3`, `crowd=False`):** accurate live score box (`Set 1: 5-3 -> 6-3`,
                              `Set 2: 0-0 -> 4-4 -> final 1-0 sets, 4-5`), exact player name tags, best-of-only 6-tile stats
                              card ("Verified 90%+"), top-left logo, zero black gaps, last clip ending before net handshake.
                           3. **Two final polish items caught by eye check (Step AH30, `$0` API):**
                              - `portrait.py` missed `face_recognition_sface_2021dec.onnx` locally (no intro `versus` team
                                card yet) -> pull `assets/models/sface/face_recognition_sface_2021dec.onnx` via allowed
                                `modal volume get`, run `portrait.py` + `versus.py` (`versus-m1-{wide,tall}.mp4`).
                              - 6-tile stats card duplicated the same `32 s` rally as both `Longest rally served` (server)
                                and `Longest rally` (winning pair) -> deduplicated in `score_bridge.build_proven_stats_card`.
                         - **Steps AH30–AH33 (`$0` API, zero Modal compute, `88 GB` free, `wide.mp4` + `tall.mp4` `137.7 s`):**
                           1. **Verified on `5bffc90`:** deduped 6-tile stats card (`Best server 67%`, `Longest rallies 9.7 s`,
                              `Longest rally served 32 s`, `Serve pts won 67% / 62%`, `Average rally 8.2 s`), closing
                              post-match walk-to-net handshake trimmed cleanly (`dead_t + 2.0 s` on final match point),
                              SFace model copied via allowed `modal volume get`, intro `versus` cards rendered (`6.5 s`).
                           2. **Owner review of `v8b/tall.mp4` (Step AH33, 15 December 2026) — 5 concrete defects caught & fixed:**
                              - **Erratic pan ("I feel dizzy": `13–14` direction changes, `1,429–1,670 px/s`, pre-serve
                                `±127 px` swings):** replaced `tallfollow.py` whip-pan with cinema-grade `_cinema_pan`
                                (pre-serve stillness lock via `serve_frame` from `reel_points.py`/`render.py`, inner `48%`
                                dead zone, `200 px/s` speed cap / `320 px/s²` accel cap, `1.5 s` direction-reversal dwell).
                              - **Soft/upscaled faces & looking-down poses (`0.005–0.196`):** added `portrait_film.py`
                                (`$0`) scanning whole-film `ident.json` for upright close-up `120–240 px` 4K faces across
                                all 85 minutes (changeovers/walk-ups) instead of only 7 action clips.
                              - **Clip 2 started `4.2 s` before real serve:** preserved `ball_verified_serve` in
                                `fast_points.py` and `score_bridge.snap_serves_from_engine` (storing `engine_serve_t` for
                                exact `scorebox.py` / `refine_fastreel_points` lookup) so pre-serve chatter never drags
                                clips backward.
                              - **Clip 2 replay showed wrong partner (`who = 2` while partner hit off-screen):** added
                                `fast_points.ball_hit_player` requiring the replay player to be the closest near player to
                                the tracked ball at `t_`, plus tall replay ball-center bias in `render.py`.
                              - **Owner decision (15 December 2026 — Option 1):** select the match's best rallies (`>= 10 s`)
                                across ALL sets and games (`score_bridge.select_best_stretches`), showing the live TV
                                point-by-point score box on sure games and honest set-only TV score (`0-0` / `1-0`, zero
                                guessed games/points) on unsure-game marathons, guaranteeing `>= 2` clips per set and
                                `>= 2` live-scored clips when available — never forcing a boring `6.8 s` routine error.
                         - **Steps AH34–AH41 (`v8c/` Option 1 reel delivered 7/7 PASS on 15 December 2026, `$0` extra API, zero Modal compute, `79 GB` free):**
                           1. **Verified in AH34:** cinema pan cut Clip 1 path `2,118 -> 445 px` (`13 -> 2` reversals), Clip 2
                              path `3,114 -> 974 px` (`14 -> 5` reversals, pre-serve `801 -> 34 px`); whole-film 4K portraits
                              (`portrait_film.py`) jumped from `0.005–0.196` to `0.129–0.237` (4/4 sharp correct players).
                           2. **Closed all AH36–AH40 visual QA items on `main` (`6af38e9`, 6/6 highlight test suites green):**
                              - **Serve start (`fast_points.ball_flight_records`, `first_rally_chain_start`, `score_bridge`):**
                                net-crossing anchor + walk-back through clean court flights (`body <= 0.70`, `travel >= 140 px`)
                                stopping at the first high-body serve shot (`body > 0.70`, `travel >= 200 px`, `|dx| >= 175 px`
                                or toward-net) and pre-serve pause guard -> all 6 clips within `<= 0.46 s` of human eye ground
                                truth (`c0 14.38`, `c1 40.87`, `c2 92.79`, `c3 109.94`, `c4 139.77`, `c5 169.06`), zero walk-up
                                chatter and zero pre-serve bounce triggers.
                              - **Replays (`closeup.py`, `fast_points.py`, `render.py`):** real-swing floor
                                (`MIN_REPLAY_WRIST_SPEED=0.08`), near-only height/foot guard + non-body flight-endpoint check
                                (`max_body=0.55`, `min_far_end_dist=150 px`), crisp `3.3 s` slowmo (`before=1.1, after=0.55`)
                                with tail-framing gate (`min_share=0.82`, `min_tail=0.85`), and dynamic horizontal edge pan
                                (`VX` from `centre(nf)` in `render.py`) eliminating the 267 px left/right tall dead border.
                              - **Wide intro card & `who.py` safety:** moved `wide` `"GAME ON"` plate above all four faces
                                (`size=96` at `(960, 205)` in `versus.py`), and added `who.validate_answer_pairs` refusing
                                stale track-name answers that mix non-partners onto an observed near pair.
                           3. **Final `v8c/` QA scorecard (Mac AH41, 15:59 Thailand time — 7/7 PASS):**
                              - Files: `~/kicksmash-local/unseen-7788/v8c/tall.mp4` (`157.1 s`, `83.1 MB`) and `wide.mp4`
                                (`157.1 s`, `159.0 MB`), `Rebellious Way` (`kicksmash-music-bounce.mp3`), `crowd=False`, `v8b/` kept.
                              - **7/7 PASS:** Serve start (6/6 by eye, `~1.2 s` before serve), Replays (2/2 real hits, ball in
                                frame, zero edge cut through frame 8), Pan (`429–432 px/s` max, `0 px` pre-serve drift),
                                Score box (Set 1 `0-0` sets-only; Set 2 G1 live `0-0`, G4/G7 `1-0` sets-only, G9 live `4-4, 40-40`),
                                Stats card (6 tiles, zero duplicates, `"Verified 90%+"`), Intro cards (`wide` + `tall` 4 sharp 4K
                                faces, zero `"GAME ON"` overlap), Ending (no walk to net, `0` black gaps >= 0.3 s).
                              - **Optional polish noted for owner review (not failures):** only 2 replays survived strict swing/body
                                gates (both Pair A), and Clip 3 (`Set 2 G1`, live-scored) trimmed to `9.8 s` once its real serve
                                anchored at `92.79` (vs `15–31 s` on the other 5 clips). Awaiting owner watch & sign-off before
                                any further edits or Modal promotion.
                         - **Steps AH42–AH54 (`v8d/` borderless A/B, owner framing & slow-mo decisions, and center-tracking tall pan, 15–16 December 2026, `$0` extra API, zero Modal compute):**
                           1. **Verified on Mac (`v8d/`, `69 GB` free):** `wide.mp4` (`173.17 s`, `186.1 MB`) and `tall.mp4`
                              (`173.17 s`, `129.8 MB`) synced with 6-tile verified movement/serve stats card via `court.json`
                              4-corner homography fallback (`score_bridge._load_court_homography`), synced Bounce soundtrack
                              (`local_finish.infer_music_params`, silent over `0–5.8 s` intro), single-point `c1`, community
                              end card on both wide and tall, and exact serve timing on `c0` (`14.38`) & `c2` (`80.05`,
                              `fast_points.first_rally_chain_start` late-crossing & mid-rally `is_serve_shot` guard).
                           2. **Borderless A/B proof & Owner decisions (16 December 2026):**
                              - **Tall framing — Option B (`TALL_VIEW=810, TALL_FILL=blur`, darkened blurred ambient bands) is
                                now the default for fixed back-glass phone mounts.** Measured on Clip 1: `ab-ambient-810.mp4`
                                kept `89.8%` ball-in-view vs `79.5%` on `ab-fullbleed-608.mp4` (~2x more misses). Full-bleed
                                9:16 (`TALL_VIEW=608`) stays supported when a camera is mounted on a tripod several meters
                                behind the back glass.
                              - **Slow-motion style — Option S2 (post-clip 4K 2x slow-mo replays) ships for `v8e`; Option S1
                                (inline `0.5x` mid-rally speed-ramp slow-mo inside the live rally with slowed real court audio
                                and frozen camera, inspired by the Pro Padel League reference reel) is added to the roadmap as
                                a selectable slow-mo style once the current v8 goal is closed.**
                           3. **AH54 center-tracking pan upgrade (`tallfollow.py`):** owner review of AH53 `v8d/tall.mp4`
                              caught that the edge-hugging taut-string planner backed away *opposite* to a flying ball
                              (`~28.5%` opposite-direction rate) while ignoring `active_player_x` during 70% ball-detector NaN
                              gaps. Replaced with fused ball + active-player zero-phase center-tracking (`_fuse_ball_players`
                              + `0.54 s` zero-phase Gaussian peaking at racket impact -> cuts opposite-direction pan ~7x to
                              `~4%` and keeps the ball in the middle 60% of the frame), plus `ball_x` `own`/quality flight
                              priority, `y`-edge (`40–1040`) + `<6 f` / `>3000 px/s` teleport cleaning, and `reel_points.py`
                              `tallfollow.py` mtime invalidation + `.follow.json` retention.
                         - **Steps AH55–AH67 (`v8e` local Mac candidate: `6/6` exact serves via `effective_net_y`, corner-holding center-track pan, and full eye-check pass, 16 December 2026, `$0` extra API, zero Modal compute):**
                           1. **Exact serve timing (`6/6` clips, `fast_points.py` `692df47`):** added `effective_net_y`
                              to refine a low `court.json` net baseline (`632.0 -> 574.6` on the 14 December film) from
                              cross-court ball-flight pairs spanning both halves clamped by near-player feet, plus a
                              single preceding-serve hop in `first_rally_chain_start` (`anchor - orig_start <= 0.50`,
                              gap `<= 1.25 s`). Result on the unseen 14 December film: **`6/6` serves exact** (`c0`
                              14.38, `c1` 54.49 opening directly on the far serve with the 3.5 s walk-back gone, `c2`
                              80.05, `c3` 113.88, `c4` 143.71 far-right serve + near-right receiver framed cleanly,
                              `c5` 173.31).
                           2. **Corner-holding & gap-safe tall pan (`tallfollow.py` `633f31e`–`47d1c47`):** tightened
                              `in_srv` clutter filtering, capped wall-vanish ghost holds to `0.8 s`, added smooth
                              deep-corner holding + outer-wall glide (`c3 01:36` holds `VX = 1099–1107` cleanly until
                              the hitter leaves the camera frame), skipped the `b0` hold when a `> 1.8 s` gap opens
                              with the active player already `> 420 px` off-crop (cutting `c0` empty court from `3.0 s`
                              to `~0.5 s` with no empty-court U-turn), and widened gap-end transitions to `0.70 s` with
                              gentle `0.50 * s` blending (fixing `c5` opposite-direction pan `12.5% -> 9.3%`). Also
                              widened Replay 1 (`zoom = 1.0`, `after = 1.15 s`) so the contact stays clearly visible.
                           3. **Verified local Mac `v8e` candidate (`118 GB` free; `v8b/` and `v8c/` intact; `$18.30 / $20.00`
                              total paid API on this film, `$0` extra in AH55–AH67, zero Modal use):**
                              - `~/kicksmash-local/unseen-7788/v8d/wide.mp4`: `171.30 s`, `183.3 MB` (AH64 `6/6` timing).
                              - `~/kicksmash-local/unseen-7788/v8d/tall.mp4`: `171.30 s`, `136.7 MB` (AH67 pan, Option B
                                darkened blurred ambient bands, Option S2 4K 2x slow-mo replays).
                              - **Measured scorecard & eye check (`8/8` Python test suites pass on `47d1c47`):** ball
                                in-view **`96.8–100.0%`** across all 6 clips (`0 f` longest out on `c0–c3`, `3–4 f` on
                                `c4–c5`), opposite-direction pan **`<= 9.3%`** on all 6 clips (down from `~28.5%`
                                pre-AH54), and **all 6 clips clean by eye**. Remaining numeric gate items are pan mean
                                speed (`4.40–5.16 px/f`) and reversals (`0.36–0.41/s`), not lost play; awaiting owner
                                visual sign-off before choosing whether to tune pan calm-down or validate on a 3rd
                                unseen 4K match locally on Mac before any Modal production transition.
                   - **Steps AH68–AH87 — `v8f` + `v9` standards proven locally on Mac (`d53c80c`, 17–18 December 2026,
                     `$0` extra API, zero Modal use, `108 GB` free disk):**
                     1. **Automated QA & preflight gate (`reel_qa.py`, `test_reel_qa.py`):** Added 2-second
                        `--preflight --strict` dry-run and full-render `--strict-qa` verifying ball coverage,
                        containment (`in_view >= 98%`, `margin80 >= 94%`, `out_streak <= 4`), opposite-direction pan
                        (`<= 10%`), server framing (`>= 91 px`), zero body-overlap false balls, zero empty crops,
                        far-court glare suppression (`exposure.py`), replay merit (`select_v8f_replays`), clean audio
                        ending (`<= -30 dBFS`), and explicit `bt709` VUI tags before showing any reel to the owner.
                     2. **Tracking, pan, and trim fixes (`tallfollow.py`, `ball_tracknet.py`, `score_bridge.py`):**
                        - 2-view 4K TrackNet ball tracking with zero body overlap (`53.45%` mean real-play coverage
                          across all 6 clips), plus endpoint-aware bench-ball / `> 850 px` 2-ball teleport filtering
                          in `ball_x()` (dropping `c2`'s stray outer-bench rolling flight).
                        - Zero-reversal 3-frame QA chord cap + `2.5x` emergency edge catch-up in `_brake_opposite()`
                          and sideline-striker active-gap smooth in `_offline_pan()` (`c3` `01:26` near-right hitter
                          reaches `100%` in crop; opposite-dir pan **`0.9–6.2%`** across all 6 clips; `in_view`
                          **`98.6–100.0%`**; longest out-of-frame streak **`<= 2` frames**; server margin
                          **`>= 97.6 px`**).
                        - `trim_dead_tail_from_ball_and_tracks()` trims post-point walking/celebration huddles
                          (`c4` `164.03 -> 155.37`, `new_last 153.63`) anchored on the last substantial rally shot;
                          `select_v8f_replays()` enforces strict winner visibility and skips half-off-screen edge
                          cut-offs (`0` awkward replays on this match).
                     3. **`v9` 3D physics & broadcast trail (`ball_3d.py`, `test_ball_3d.py`, `local_finish.py --v9`):**
                        Monocular 3D trajectory solver with gravity/drag + homography/court-camera calibration
                        (`f = 1980.3`, mean reprojection `2.68–3.47 px`), court-wide verified 3D fastest hit
                        (`81.0 km/h` on `c1` `64.77–65.10`, `net_clear +0.40 m`, `reproj 2.62 px`, `11 obs`) rendered
                        on the stats card (`"81 km/h · Fastest hit"`), and Approach B broadcast comet trail
                        (`REPLAY_TRAIL=1`) wired for winning slow-mo replays.
                     4. **Verified Mac outputs (`QA_VERDICT PASS`, `0` failures, `bt709 ×3`, eye-checked; `v8b/v8c/v8d`
                        untouched):**
                        - `~/kicksmash-local/unseen-7788/v8f/wide.mp4` (`154.6 MB`, `154.09 s`) and `tall.mp4`
                          (`117.6 MB`, `154.09 s`).
                        - `~/kicksmash-local/unseen-7788/v9/wide.mp4` (`154.6 MB`, `154.09 s`) and `tall.mp4`
                          (`117.9 MB`, `154.09 s`).
                     5. **Open follow-ups before Modal production transition:**
                        - Gate verified net-crossing shots in `ball_3d.py` with `net_clear >= -0.05 m` (Mac noted one
                          non-fastest `c0` arc verified with `net_clear = -0.255 m`).
                        - Visually verify the `v9` Approach B broadcast comet trail (`REPLAY_TRAIL=1`) on a match
                          that has a clean near-court winning slow-mo replay (`unseen-7788` honestly had `0` replays).
                        - Validate the full automated `v9` pipeline on 2–3 additional unseen 4K matches locally on
                          Mac to prove first-run reliability before any Modal production deploy.
                   - **Steps AH88–AH104 — 6-rule tall-crop overhaul (`920 px`), QA v2.1, honest sets-only decision, and
                     `v9` Mac delivery (`9d97440`, 18 December 2026, `$0` API, zero Modal use, `102 GB` free disk):**
                     1. **6-rule panner overhaul & `920 px` tall crop (`tallfollow.py`, `render.py`, `test_tallfollow.py`
                        `ok 88`):** Exact 2-deque funnel taut-string corridor panner (`_taut_string_knots`), symmetric
                        zero-phase Lipschitz corridor (`_propagate_lipschitz_corridor`), ball-proximity hitter physics
                        (`<= 280 px` when ball visible + 2-frame sustained wrist swing), gap-free serve follow-through
                        envelope, non-worsening short V-dip flattener (`_flatten_short_reversals`), and exact
                        `dead_frame` parity + dead-end tail ball hold. Drove Mac preflight issues down from `45 -> 0`
                        across all 6 clips: `in_view` **`99.2–100.0%`**, `m80` **`95.1–100.0%`**, `c60`
                        **`84.5–99.0%`**, opposite-dir pan **`2.4–7.5%`**, mean speed **`3.05–4.74 px/f`**, reversals
                        **`0.18–0.35 /s`**, 3 s burst **`1–2`**, overshoots **`0`**, server body **`0.98–1.00`**, active
                        hitter **`0.93–1.00`** (`0` blind wrong-side).
                     2. **`v9` 3D physics & QA v2.1 (`ball_3d.py`, `reel_qa.py`, `score_bridge.py`, `test_reel_qa.py`
                        `ok 51`, `test_ball_3d.py` `ok 29`):**
                        - Gated verified net-crossing shots with `net_clear >= -0.05 m` (`0` under-net shots) and
                          measured `[v9]` 3D coverage lift over each clip's played rally window `[serve_t .. dead_t]`
                          (**`+5.13% >= +5.0%`** without dead-tail dilution; fastest hit **`81.1 km/h`** on `c1`).
                        - **Owner decision — Option A (18 December 2026):** Low-angle backlit footage on `unseen-7788`
                          (`60–120 px` far court) prevented proving all 7 Set 1 games from video (`0/6` deciders `sure`
                          on native 4K crops). Updated `reel_qa.check_titles_and_scorebox` + `_proven_games_for_clips`
                          to fail only when a mathematically proven game (`honest.tiers`, `GAME_SURE = 2.94`) is dropped,
                          while accepting honest sets-only boxes when games are unproven (`c2` shows proven sets + games;
                          `c0/c1/c3/c4/c5` show honest sets-only; never display guessed game numbers).
                        - **Mid-point stretch truncation fix (`c5`):** Bumped `pad_after` from `5.5 s -> 8.5 s` in
                          `select_scored_stretches` / `select_best_rallies`, added a `stretch_end`-pin truncation guard
                          in `reel_qa.check_midpoint_cut`, and extended `unseen-7788` `c5` stretch by `+3.8 s` so `c5`
                          ends cleanly at `4437.98 s` film (`1.8 s` after the `4436.2 s` net drop, `0.000 s` drift on
                          `c0..c4`).
                     3. **Verified AH104 Mac outputs (`PREFLIGHT_VERDICT PASS` `0` issues, `QA_VERDICT PASS` `0`
                        failures, `bt709 ×3`, frame-level eye check passed; `v8b/v8c/v8d` untouched, prior build saved
                        in `v9/old-ah87/`):**
                        - `~/kicksmash-local/unseen-7788/v9/wide.mp4` (`151.6 MB`, `158.358 s`, `1920×1080`, `bt709 ×3`).
                        - `~/kicksmash-local/unseen-7788/v9/tall.mp4` (`106.1 MB`, `158.358 s`, `1080×1920`, `920 px`
                          crop, `bt709 ×3`).
                     4. **Step AH105 / Path B — QA v2.2 acceleration/twitch/whip gates + ADMM zero-phase pan ease-in/out
                        (`de5a881` PR #647 + `9504c55` PR #648, 18–19 December 2026, `$0` API, Mac only, zero Modal use):**
                        - **Root cause proven on AH104 `v9/tall.mp4`:** Mac OpenCV phase correlation across all `4739`
                          frames proved the AH104 tall pan jumped from dead stop to full speed (`14.9 px/f` source /
                          `17.6 px/f` on screen) in `1` frame (`31` dead-stop starts `> 12 px/f`, `2` 4-frame twitches
                          at `c3 @ 89.11` & `c5 @ 127.06`, and `c0 @ 20.95` spiking to `26.8 px/f` on screen /
                          `22.4 px/f` source).
                        - **QA v2.2 (`reel_qa.py`, `test_reel_qa.py` 58 checks):** Tightened `check_pan_smoothness` to
                          enforce `max_peak_pxf <= 16.5`, `max_accel_pxf2 <= 2.5` (including the pre-serve dead-stop
                          launch transition), `jolt_frames` (`> 6.5 px/f²`), and `0` `<= 6`-frame `±4.0 px/f` twitches,
                          plus 2-frame sustained wrist speed parity in `render.py`.
                        - **Zero-phase ADMM pan ease (`tallfollow.py`, `test_tallfollow.py` 100 checks):** Replaced
                          causal 2nd-order acceleration limiting with `_ease_pan` (box-constrained least-squares ADMM
                          QP inside the planner's ball, server-box, and 78% hitter corridors, tuned to `acc <= 2.25`,
                          `peak <= 15.8`, `0` 6-frame twitches) plus `36 px` server arm breathing room in
                          `_pick_serve_init_ex`.
                        - **Verified Mac `v9` outputs (`PREFLIGHT_VERDICT PASS` `0` issues, `QA_VERDICT PASS` `0`
                          failures under QA v2.2, `bt709 ×3`; `v9/wide.mp4` untouched, prior tall saved at
                          `v9/old-ah104-tall.mp4`):**
                          - `~/kicksmash-local/unseen-7788/v9/tall.mp4` (`110.9 MB`, `158.358 s`, `1080×1920`,
                            `bt709 ×3`).
                          - OpenCV 4739-frame on-screen motion verification: `c0` peak `26.8 -> 18.5 px/f`,
                            `> 8 px/f` 1-frame speed jumps `138 -> 0` real (`c4 @ 102.90` band crossing verified smooth
                            on full-frame court line), dead-stop `> 12 px/f` starts `31 -> 0` real, `0` twitches on
                            source path (`twitches == []`; `c0 @ 20.75` ramps smoothly, `c3 @ 89.11` twitch gone).
                     5. **Open follow-ups after owner review of smooth AH105 `v9`:**
                        - Optional: shift `c1` `+0.0 s` serve hold further left (`c0` and `c3` are already pinned at
                          the `920 px` crop right limit `VX0 = 1000` where the server stands at the camera edge;
                          `c2`/`c4`/`c5` are fully framed at `+0.0 s`).
                        - Visually verify the `v9` Approach B broadcast comet trail (`REPLAY_TRAIL=1`) on an elevated-angle
                          unseen match with proven winning slow-mo replays, plus 2–3 additional unseen 4K matches locally
                          on Mac before any Modal production deploy.
                        - **Roadmap item (owner, 15 Dec 2026):** Option S1 slow-mo style (after current v9 baseline is
                          signed off).
                   - **Steps AH106–AH129 — WASB-HRNet 2-view 4K ensemble, continuous 3D tennis-ball fireball (Option 1),
                     far-serve framing fix, and non-circular QA v2.8 (`7d57e03`, PRs #650–#670, 19 December 2026, `$0` API,
                     Mac only, zero Modal use, `~100 GiB` free disk; full session handoff in `docs/HANDOFF.md`):**
                     1. **WASB-HRNet + TrackNetV1 2-view native-4K ensemble (`ball_wasb.py`, `ball_tracknet.py`,
                        `ball_3d.py` `SIM_VERSION=12->13`):** Owner approved official Apache 2.0 `wasb_tennis.pth.tar`
                        (SHA-256 pinned in `~/kicksmash-local/models/`). Fixed MPS device selection, 60 fps time-offset
                        calibration, residual-verified LM depth re-anchoring, `obs_uv` spin-lock preservation, fast 4K
                        static-arc veto, `wasb_*` cache preservation, and local-first music auto-discovery
                        (`discover_music_file`). Passed **72-frame native-4K 3-frame-strip eye audit (Step AH125):**
                        `34/36 (94%)` real on-ball (`<= 55 px` 4K), `32/36 (89%)` tight (`<= 24 px`), `2/36` no-ball
                        locks, `32/36 (89%)` `sim_confident` (`66/72 = 91.7%` combined), with `PREFLIGHT_VERDICT PASS`
                        (`0` issues) across all 6 clips (`c0 99.6%/1f`, `c1–c4 100%/0f`, `c5 99.8%/1f`).
                     2. **Step AH128 owner watch + Mac read-only diagnostic on `fire4-ah126-qafail/tall.mp4`:** Caught
                        three defects QA v2.7 missed: (a) `c3` (`01:17`) near-right corner server sits outside the 4K
                        back-glass camera lens (`VX=1000` already at right edge); (b) `c4` (`01:40`) far-team serve
                        (`serving_team=0`, `far: []` in tracks) fell back to team-1 near receiver `P2` (`VX=928`) in
                        both `tallfollow` and circular `check_server_framing`; (c) `fire_trail_3d` hid `sim_blind` arcs,
                        causing `106` mid-rally fireball on/off dropouts (`visible = 34.6–56.5%`) while QA checked
                        `continuous_arcs` (`100%`) with zero rendered-dropout check.
                     3. **Step AH129 (`7d57e03`, PR #670 — in flight on Mac via `#374` `7868910061`):**
                        - **Owner decision (19 Dec 2026 — Option 1 + tennis-ball size):** `fireball.fire_trail_3d`
                          defaults to `allow_blind_sim=True` (`0` mid-rally dropouts, smooth `0.72` soft strength on
                          `sim_blind` vs `1.0` observed / `0.92` tight), and `depth_scale_3d(dist_m, focal_px)` +
                          `draw_fireball` (`r_head=4.2*sc`, `glow_sig=3.2*sc`, `max_len=85*sc`) match true `6.54 cm`
                          tennis-ball diameter 1:1.
                        - **Audio-hit-anchored 3D blind bridges (`ball_3d.py` `SIM_VERSION=13`):** `_bridge_multi_legs`
                          anchors long blind-gap strike knots to real `points.json` audio `hits_s` + tracked player 3D
                          positions (`0.000 m` seams, `max_z <= 5.8 m`).
                        - **Untracked far-serve framing & non-circular QA v2.8 (`tallfollow.py`, `reel_qa.py`):**
                          Never frames a receiving-team player on serve; untracked far-team serves (`c4`) frame the
                          full far baseline `[640, 1280]` (`VX in [360, 640]`); QA v2.8 enforces rendered fireball
                          `visible_pct >= 98%` & `dropout_count == 0`, strict serving-team/far-baseline checks,
                          sensor-edge pin checks (`c3`), `ball_near <= 150 px`, and `n>=8` discrete `h_allow`.
                     4. **Next after Step AH129 verification:** Fix `far: []` in `tracks/*.json`, then prove `>= 95%`
                        first-run reliability with zero parameter changes on 2–3 brand-new unseen 4K matches locally on
                        Mac (including a tripod-behind-glass match with winning replays for `REPLAY_TRAIL=1`) before
                        any Modal production deploy.
                   - **Open follow-up from Steps T–U:** `/vol/gallery/faces.json`'s template for the owner matched another
                     player at `0.615` (`0.256` on the true track), causing swapped far-pair guesses; rebuild the owner's
                     gallery template cleanly when approved by the owner.
           - **A lesson from the narration tests (6–7 December), for this stage:** a typed score fits almost any
             list when few winners are read, so the engine's line after the recount proves little under about
             three quarters of the winners read. And one set by a low, wide camera close to the glass left 12 of
             49 ends unseen after two looks: the escalation cannot repair a poor camera place.
       - **Option 2C, highlights & benchmark modules shipped to CI (8–9 December 2026, zero schema changes):**
         `escalate.py` (selective escalation planner & 4K camera-call crop extractor), `portrait_checks.py`
         (wired into `portrait.py`: cage-mesh + glass-reflection occlusion filter & profile-photo fallback),
         `ball_clean.py` (wired into `ball_far.py`: static net-band cluster suppression & glass-foot bounce
         recovery), `rally_rank.py` (v8 fast-reel rally ranker & "one clip, one point" guard), `slowmo.py`
         (Step 8 native-60fps 2x slow-mo & unshrunk 4K camera-call replay builder), `movement.py` (Steps 3/7/8
         court homography, tactical zone shares, near-side shot speed physics with `<=10%` honesty gate,
         `/api/admin/match-stats` + 6-tile `cards.py` builder + Python-to-Postgres contract test in
         `tests/movement.test.ts`), `serve_filter.py` (Step 1 stage-2 candidate filter, warm-up/break detector,
         edge-safe 3-player serve scorer, 60 fps contact snapper, fault-to-second-serve linker), `option2c.py` +
         `option2c_runner.py` + `modal/option2c_job.py` (two-pass Option A orchestrator, match-folder runner, and
         Modal CPU worker), `archive_plan.py` (1 TiB Modal -> 20 TB Google Ultra Drive offload planner),
         `gemini_point_reader.py` (opt-in production Gemini 4K point-end adapter with `8192` token floor, budget
         cap, and `429` hard-stop), `bench_compare.py` + `modal/validate_modules.py` (multi-model + N-way
         consensus comparator), `modal/serve.py` & `modal/fastreel.py` reliability hardening (orphan temp cleanup,
         atomic JSON writes, bounded 5xx retries on upload/publish callbacks), `scripts/bench/report_all.py`,
         `stream_ttft.py`, and `size_and_replay.py` (Roadmap item 6 analyzers & Modal harnesses), and
         `tests/highlights-python-ci.test.ts` (wiring `test_point_end.py`, `test_stamp.py`, `modal/test_links.py`,
         `modal/test_serve.py`, and repo-wide `py_compile` across all `scripts/**/*.py`).
   - **Music from the Epidemic Sound API** (the owner, 7 December 2026: "add epidemic api for royalty free
     soundtracks, 11labs is only good for voiceovers"). `scripts/highlights/epidemic.py` searches the catalogue in
     plain words, reads a track's beats and its best part, fetches the `.mp3` with a `.json` beside it, encodes
     normalized 10 s `preview-<name>.m4a` clips (`make_preview`), and resolves tracks safely (`resolve_track`);
     `fastreel.py` `track_of` delegates to `resolve_track` (preferring paid `.mp3` over `.m4a`, letting a paid
     `kicksmash-music-bounce.mp3` override `warm-bounce.m4a`, rejecting `may_publish: false`, and clamping late drops
     before an 8-bar loop overflow). `scripts/highlights/modal/epidemic.py` (`kicksmash-epidemic`) searches, fetches,
     and builds previews directly onto `/vol/assets` on Modal using `modal.Secret.from_name('epidemic-secret')`.
     Verified live on Modal (8 December 2026): search returned 20 tracks and one Free-plan trial fetch wrote
     `/vol/assets/trial/kicksmash-music-bounce.mp3` (`6.3 MiB`), `preview-bounce.m4a` (`161.2 KiB`), and metadata
     (`may_publish: false`, `bpm: 125.0`, `drop: 65.04`), leaving live `/vol/assets/preview-bounce.m4a` untouched.
     - **The licence decides (owner decision, 9 December 2026).** The Free plan (25 music downloads in all) is for
       non-commercial prototyping: no public licence, nothing may be published commercially. A paid plan (Scale)
       carries the commercial licence and stays parked until commercial launch. A track fetched on the Free plan
       lands in `assets/trial/` (and its preview in `assets/trial/preview-<name>.m4a`). Private prototype reels
       (`wide.mp4`, `tall.mp4` via `fastreel.py`, `allow_trial=True`) and match-page previews (`GET /music/<track>`
       in `serve.py`) now play `assets/trial/` tracks when no paid root track exists, while paid tracks in
       `/vol/assets/` still win when present. Public `share.mp4` remains strictly match-sound-only (`join`), so no
       Free-plan trial track ever reaches public social posts.
     - **Live Free-plan test (7 December 2026):** `EPIDEMIC_API_KEY` verified live. Fixed three real-API mismatches in
       `epidemic.py`: ignored `isPreviewOnly` (known API issue where downloadable tracks carry `isPreviewOnly: true`),
       converted `highlights` `from`/`to` from milliseconds to seconds, and parsed the `/tracks/metadata` JSON list.
       Verified `search` (20 tracks for `"EDM deep bass"`, 120–140 bpm) and one trial `get` into `trial/` ("Like a
       Hurricane (Instrumental Version)", 125.0 bpm, drop 64.8 s, 6,241,804 bytes, `may_publish: false`, repeat call
       cached). 1,100 of 25,000 Free credits spent (1,000 for 1 download, 100 for 1 stream probe); 24 music
       downloads left.
     - **Decided (9 December 2026):** `epidemic-secret` is stored in Modal on the Free plan for private prototype
       reels; re-deploying `fastreel.py` and `serve.py` activates `trial/` playback on Modal, and Scale upgrade is
       parked until commercial launch.
   - **Definitions for each point** (step 19):
     - **Point start:** the racket contact of the first serve. A fault or a let does not start a new point.
     - **Rally start:** the contact of the serve that is played.
     - **Point end:** the first frame where the ball is dead by the rules: the second bounce; the ball out
       (on the floor out, or on the mesh or the glass before it bounces on the opponents' side); the net,
       when the ball does not cross; the ball hits a player; a double fault.
     - The players' reaction is not the end. It is recorded separately, for the reel.
     - **Serves:** each one in order, as `in`, `fault` or `let`.
     A statistic with no check of its own (the number of lets) is only as sure as the picture: the score
     has the set scores and the server order to correct it, a let has neither.
   - **The scoring clock** (the Mac's step 17, 4 December 2026). A cut from `-ss a` starts at the first frame at or
     after a, up to one frame later, and the scorer gave its first frame the time a; so the best offset was -1 in some
     windows and 0 in others, and most "wrong" detections were on the real ball one frame away. `ball_score_film.py`
     now takes each frame's real time from the film (`frame_times`). The detector did not change: **match4 rises from
     77.0% / 89.0% to 81.0% recall, 93.6% precision**, with offset 0 the clear best. **zetn (step 18, the same fix,
     offset 0 the best): 85.4% recall, 86.0% precision, 88.6% on faults only** (was 74.5% / 73.9%); of its 15 remaining not-hits, 5 are detector faults (printed
     letters on the net band, spots by a paddle with no ball), 5 are weak marks, and 5 are a big blurred near ball or a
     streak whose centre differs by more than 15 px.
   - **The ball detector on a new court** (the Mac's step 15 marks: 5 points of match4, 5 of zetn; at most 3 helpers,
     4.44 GB at the most). On match4, which it never saw, strict spots + following + gap filling, with no retuning and
     no trained check: **77.0% recall, 89.0% precision** of 126 marked balls (`scripts/highlights/ball_score_film.py`,
     each window cut from the original with production's tone map; the cut starts one frame early, so offset -1 is the
     true clock). On match2 the same steps gave about 71–73% at 93%. The colour limits measured on match2 hold. zetn's
     full film is not on the store (only a 196 s clean4k clip), so the Mac scores zetn with the same script.
   - A film from a Mac reaches the store in 2 GiB pieces (`split -b 2g`, then `modal volume put --force` for each
     piece, retried alone). One `modal volume put` of 54 GB failed on a single 502 from the storage provider and
     cannot continue a broken upload. The pieces are joined on Modal and checked against the exact size.
   - **The serve finder, leave-one-film-out on three films** (issue 374, steps 8 to 9, 3 December 2026). The third
     film has 193 serves confirmed at 4K (143 near, 50 far) and 1,214 checked non-serves. The models get raw 4K frames
     (no JPEG); skeletons run at 20 a second.
     - Within 1 s, stage 1 finds 96% (zetn), 91% (match2) and 96% (match4, an upper limit: its labels come from stage 1
       marks) of the serves. The new court and the lower camera do not lower it. A second training film nearly
       doubles stage 2.
     - To the frame it fails: about 31–35% of serves within ±3 frames, about 10% within ±1 frame. Skeletons at 20 a
       second cannot place a hit to one frame. A frame-exact contact (shot speed) comes later, from 60 fps clips
       around a mark that is already right.
     - Stage 2 as a filter: it removes 40–52% of the marks and keeps 97% of the serves, but 547–825 marks a film stay.
       The 4K AI reader at $0.079 a mark would cost $43–65 a film, against $2 for a whole reel. So the AI reader
       cannot check every mark.
     - Step 10, a decoder over time (one serve a point, or a fault and a second serve 2–8 s later): no. It leaves 3–5
       marks a serve; on match4 half of the extra marks lie in breaks and warm-up.
     - Step 11, the sound gives the points: no. The phone's microphone behind the glass hears the serve or the return
       for about one serve in three, and a four-player gate drops real serves (the near server is often at the edge).
       Only 17–27% of serves stay.
     - Step 12, a cheaper look at every mark: the Mac's triage sheet, four marks on one picture (1792x2144 px; far court
       shrunk 2x, near half 6x; at t-0.5 s and t+0.3 s). By eye on the Mac: of "serve" verdicts 83–94% are serves at 4K,
       of "maybe" 41–57%, and a blind 4K check of 64 "no" marks found no match serve. So it is a first pass; a kept mark
       gets a check at 4K. `scripts/highlights/triage_reader.py` makes the sheet and asks one plain call a sheet (Roteo,
       then Anthropic); `test_triage_reader.py` has 18 checks. About 150 calls a film; estimated $0.45 a film on Roteo,
       $3.60 on Anthropic.
     - The test on match4 (3 December 2026, Roteo, 108 sheets, $0.40 a run, $0.0037 and about 20 s a sheet): 193 serves,
       118 marks rejected at 4K, 120 court-triage "no" marks. First instructions: 174 of 193 serves kept (90%), 33% of
       the hard and 72% of the easy non-serves removed. The lost serves were mostly far serves with the near half empty:
       the camera is low and the near players are cut or out of the picture. With instructions that say so: 191 of 193
       kept (99%), but only 3% and 37% removed. So two shrunk frames a mark cannot both keep the serves and remove the
       marks. The reader works and is cheap; what it sees is not enough.
     - Roteo answers 503 "overloaded" at once to a request that forces a tool (`tool_choice` of type "tool"); "auto"
       works. The SDK's retries turned that into about 14 minutes a sheet before the cause was found.
6. **Roteo against Anthropic: the benchmark for a public article** (the owner, 29 November 2026: Roteo
   for the reader, Anthropic as the fallback, "trust but verify", and a Substack with the full
   results). The scripts are in `scripts/bench/` (its README lists what each one measures).

   Found so far:
   - Both answer as `claude-opus-5-5`. On identical bytes (24 frozen requests, 5 times each),
     Roteo agreed with Anthropic (21 of 39 pairs) about as often as Anthropic with itself (45%).
     One call takes about the same time (median 10–11 s).
   - Roteo bills exactly 24 more input tokens than Anthropic for the same bytes, every time.
     Something adds text to each request. Ask Roteo what.
   - At 8 requests at a time, 81 of 120 Roteo requests got 429 "Too many requests". The reader
     passed only because the SDK retried quietly, which also made a clip three times slower.
   - Roteo refuses a body over about 4.5 MB (3.5 MB passes, 5.3 MB gets 413), and refuses any user
     agent but Claude Code's until its fix (about 13 December 2026). Anthropic takes 32 MB.
   - The production reader on the 24 marked clips: Roteo 11 right, 3 wrong; Anthropic 11 right,
     3 wrong. The cost is about 76% less on Roteo (an estimate from its price list).
   - The real bill (Roteo's usage page, 30 November 2026): $13.96 in 30 days, 3,597 Opus requests and
     264 Haiku requests. The estimates for the same work were about 20–25% higher, so Roteo charges
     less than the price table in `serve_reader.py`. Roteo's own figure: "$64.32 saved", about 82% less than
     Anthropic's price.
   - The 264 Haiku requests were mostly the probe's calls of about 41 tokens, yet they cost $0.27:
     about $0.001 a request, so Roteo probably charges a minimum for each request. Confirm with Roteo.
   - Roteo refuses every request when the balance is under 2.00 (402 "Insufficient balance"). On
     30 November 2026 at about 00:30 Bangkok time the wallet reached 1.99 during a label run, and 13
     clips failed. That is our balance, not an outage: the probe counts a 402 as "balance" (48 of its
     calls that night), apart from the service's errors.
   - Roteo's real prices (to-do 10, the Roteo half; calls of known size, 30 November 2026), $ per 1M
     tokens for Opus 5.5: input 0.51, output 2.42, cache write 1.01 (twice the input, the same for a
     5-minute and a 1-hour cache), cache read 0.039; Haiku 5.5: input 0.07, cache write 0.14. Every
     request costs at least $0.001 (a tiny call, and a Haiku answer of 786 tokens, cost exactly that).
   - Each Roteo answer now carries `x-roteo-cost-usd`, the charge of that call (from 30 November 2026).
     On three 4K reader clips it was 78% of the estimate from the price table, so the 20–25% gap
     comes from the price table, not from the work. The reader now reports the billed figure.
   - Roteo's changes of 30 November 2026: `media.roteo.ai` takes request bodies up to 32 MB (the same
     key; a request over 4 MB is held in private storage for at most an hour), `api.roteo.ai` stays at
     4 MB, and the rate limits doubled (60 Claude calls a minute for each account).
   - Rate limit (to-do 2, done): on 29 November 2026, one request at a time, 24 of 24 passed; 2 at a
     time, 16 of 24. After Roteo doubled its limits (30 November 2026): 24 of 24 at 1, 2 and 4 at a time,
     20 of 24 at 8. The reel job reads 4 clips at a time and waits as `retry-after` says.

   - The byte-for-byte test again (to-do 1, done on 2 December 2026, after Roteo doubled its limits; no
     retries on either side; raw results on the store, `test/bench/fair-results-2026-12-02.json`):
     120 of 120 calls answered on each service (on 29 November, 81 of 120 Roteo calls got 429). Median
     time 10.3 s on Roteo, 10.1 s on Anthropic. Agreement on the serve (within 0.5 s, or both "none"):
     Roteo against Anthropic 49%, Anthropic against itself 58%, Roteo against itself 48%; on the 24
     bodies Anthropic was the more consistent in 11, Roteo in 6, equal in 7 (sign test p = 0.33, no
     real difference). Roteo again billed exactly 24 more input tokens on every call. Cost at each
     service's price: $0.77 on Roteo, $6.20 on Anthropic (88% less).
   - The raw results of that run and the manifest of the 24 bodies are public in
     `scripts/bench/results/`, and `scripts/bench/fair_report.py` computes every number above from the
     results file alone. Anthropic's list price for Opus 5.5 is $4 input, $20 output and $0.20 cache
     read per 1M tokens (checked 2 December 2026). The article for X is drafted; Roteo sees it one week
     before it is posted, and Erik approves the text (the owner, 2 December 2026: option A).

   Still to do:
   1. Done (2 December 2026, above).
   2. The rate-limit curve: 1, 2, 4 and 8 requests at a time; 429s and the wait.
   3. What adds the 24 tokens: Roteo's answer, in writing.
   4. The real bill: the Roteo wallet on the blockchain against the estimates, and Anthropic's cost
      report.
   5. An uptime probe every 15 minutes for 4 weeks (Haiku 5.5 and Opus 5.5 on both).
   6. Streaming: the time to the first token.
   7. Large requests up to each limit, and long context.
   8. The agent replay: the reader's exact conversations, turn by turn, to both services.
   9. Claude Code on 5–10 fixed coding tasks, through both.
   10. Prompt-cache billing: writes (2x for 1 hour on Roteo) and reads, over an agent loop.
   11. The same tests with identical headers, after Roteo's user-agent fix.
   12. Roteo's data handling and terms, in writing.
   Rules for the article: the metrics before the first run; the same code and bytes for both; list
   price on both; the test code and raw logs published; say that we know Roteo's founders and that
   nobody paid; Roteo sees the results one week before they are published.
7. **A crew's own WhatsApp group (Meta's Groups API).** The owner's decision of 9 October 2026 was
   "Telegram crew group now, Meta clock starts today". A business cannot join a group that somebody
   else made. Meta's Groups API lets the business make its own group, and players join it by an
   invite link. The API needs an Official Business Account. It allows 8 people at most and no edit
   of a message (Meta's Groups API page, read 11 October 2026). So the card would be a new
   message at each change that matters, as on LINE (`canEdit: false`). This waits for the owner: the
   Meta business portfolio, the number, and the request for an Official Business Account. Nothing in
   the repository or in production shows that these steps started.

## Open, small, and ready for the next session

Written 23 September 2026 for a clean hand-over, and checked against the code and production on 11
October 2026. The desk notes are in
`GET /api/admin/feedback?status=acknowledged`; the first eight characters of each id are given here.
Standing order 5 in CLAUDE.md applies to every one that becomes a change: mark it `shipped`, thank
the player, and invite them to try it.

1. **Security, at 100 real players.** Decided 23 September: no rotation and no hardening before that.
   Then: move the app's own connection onto the role `kicksmash` (production connects as `postgres`
   today, which bypasses Row Level Security), rotate `CRON_SECRET`, `RESEND_API_KEY` and
   `VERCEL_TOKEN`, and decide who may call `/api/admin/*`. The steps, in order, are in
   `docs/OPERATING.md` under "Security at a hundred real players". What can hold until then is held
   by `tests/security.test.ts`: every operator route checks the token first, and `kicksmash` can use
   every table. Still open on 11 October 2026: production has 21 player records, and the app still
   connects as `postgres` (`pg_stat_activity`).
2. **The desk's order after entries close: closed on 8 December 2026.** `manageDeskOrder` in
   `src/lib/domain/competitions.ts` keeps entries first while open (`entries`, `courts`, `draw`) and
   moves the draw settings and courts above the pairs once entries close (`draw`, `courts`, `entries`)
   on `src/app/t/[slug]/manage/page.tsx`. Proven in `tests/competitions.test.ts` and `e2e/tournament.mjs`.
3. **React error 418 on My matches: closed on 8 December 2026.** Opened on 11 October 2026. Root cause
   in React 19 (`react-dom-client`, `replayBeginWork` + `unwindInterruptedWork` on `HostComponent`
   tag 5): `MePage` returned unawaited async Server Components (`MyMatches`, `MySettings`,
   `SameNameCard`, `MomentsStrip`, `MyNumbers`, `NoticeInbox`, `CoachCard`) directly inside `<main>`
   and `<div data-testid="me-settings-body">`, which Flight serialized as lazy `"$L…"` children in
   their parent host elements' arrays. Because `MyMatches` finished last, its Flight row arrived after
   `<header>` and `<main>`; when hydration entered `<main>` before `MyMatches` arrived, `<main>`
   claimed `<main>`, moved `nextHydratableInstance` to `<h1>My matches</h1>`, suspended on `"$L1f"`,
   and replayed `<main>` without resetting `nextHydratableInstance` — matching `<main>` against `<h1>`
   and throwing React error 418 (reproduced deterministically when pausing the HTML stream right before
   `MyMatches`'s Flight chunk). Fixed by awaiting async Server Components before returning host
   elements in `src/app/me/page.tsx`, `src/app/p/[token]/page.tsx`, and `src/components/MyNumbers.tsx`,
   and guarded by an AST check in `tests/rules.test.ts` (0/18 hydration errors across every Flight
   chunk split and slow-trickle proxy test, cold and warm cache; `headingOrder` in `e2e/core.mjs`
   kept as-is). Extended app-wide on 8 December 2026 across all remaining Server Components under
   `src/app/` and `src/components/` (`CreateScreen`, `/[code]`, `MatchNumbers`, `/[code]/i/[invite]`,
   `ClubBits`, `CityPage`, `clubs`, `coaches/[city]`, `me/stats`, `u/[slug]`, `v/[slug]`,
   `v/[slug]/manage/[token]`, `v/[slug]/ranking`, `t/[slug]`, `t/[slug]/manage`) and upgraded the
   `asyncJsxInsideHost` AST check in `tests/rules.test.ts` to guard every `.tsx` file in the app.
4. **Four more ways to bring in a booked court: not built.** The owner asked "Some other ideas?" on
   11 October 2026, and a session named four. None is built, and none is decided. To build one is
   the owner's decision.
   - **Web Share Target**: "Share" in a platform's app lists Kicksmash, and the share opens the
     filled form. The web manifest has no `share_target` today.
   - **An `.ics` file**: a booking's calendar file, read into the form. Kicksmash writes `.ics`
     files, and reads iCal feeds for two things only: a coach's own calendar
     (`src/lib/coach/ical.ts`) and a club's bookings feed for its free times
     (`src/lib/booking/availability.ts`). It reads no booking's `.ics` into the form.
   - **A slot check**: the paste compares its day and time with the club's free court times, and
     says when the court shows free. The paste does not read the free-times cache.
   - **`/booked` in a group**: a command in a crew's Telegram group that pastes a booking there. The
     paste works in a private chat only.
5. **The paste doors wait on two outside facts.** No mail has reached book@ (`book_mail_answered`
   and `book_mail_skipped` are empty on 11 October 2026): one test mail from the owner shows whether
   Resend routes it. The screenshot read and the other AI features wait on a working
   `ANTHROPIC_API_KEY`. Since 14 October 2026 every model call answers "This API key is not scoped
   to a workspace, so this request must include the anthropic-workspace-id header with the ID of the
   workspace to use. Add the header, or use an API key that is scoped to a workspace." On 15 October
   2026 production held 41 listening items failed with that text. The key of 14 October 2026 has no
   workspace, so they also wait on `ANTHROPIC_WORKSPACE_ID` in Vercel and a deploy.
6. **Decision B: a second organiser in Phuket.** The owner chose "A now + B this week" on 11 October
   2026. B is the owner's action: one other Phuket organiser runs a weekly game for 4 weeks. On 11
   October 2026 one organiser had made matches since 10 October. The next session counts the
   organisers with a match since 11 October and reports it to the owner (DECIDING rule 37).
7. **A session by name got the personal link by email: closed on 16 October 2026.** A review found on
   15 October 2026 that a session by name could save an address on the card, then tap Leave and Join, and
   the join's invitation carried the personal link to an address nobody had proved; every later match
   email to it carried the link too. The owner chose option A, "Code first (Recommended)" (DECIDING rule
   34, "An address from a session by name"). Every door that saves an address for the session's own
   record now sends the existing 6-digit code and keeps nothing; the right code saves the address as
   proved and makes the session a full one (`askForProof` in `src/actions/emailProof.ts`, `proveMyEmail`).
   An address saved by such a session before that day keeps no proof; production held none.

Decided 24 September: `kicksmash_agent` keeps its login, and the backup of 23 September is not
compared with production (rows the old merge dropped that morning stay dropped).

## Deliberately not

- **No accounts, no passwords**, for players, coaches or clubs. A coach is a player with a role.
- **No money through Kicksmash.** No payments, no commissions, no marketplace. A player books and pays
  a court in the club's own app. Kicksmash opens the club's booking page, on the match's day where the
  platform's page takes a day, and never signs in as anybody.
- **No paid tiers** while the free plans hold. Free for every stakeholder, for good.
- **No loud bots.** No bumps, no nags, nothing about Kicksmash beyond the card's footer.
- **Nothing closed.** The API, the data and the code stay open, and every crawler is welcome.

## Parked

- **WhatsApp Channels**, which need a person on a phone to post, and there is no staff.
- **Twilio and SMS**, which need template approval and a verified business.
- **Court booking integrations** with the platforms: booking, reserving or paying for a player, or
  signing in to a platform as a player (DECIDING rule 35). Reading the free court times a platform
  shows publicly is built; the player books and pays on the platform. Whether Kicksmash may read The
  Padel Society with the owner's own sign-in (the owner's offer of 10 October 2026) waits for the
  owner's decision.
- **Player reliability and no-show stats**, which would rank people by their worst days. Still parked as
  a stat. What changed on 25 September 2026 (banter, `docs/DECIDING.md` rule 18): a third late pull-out
  in 90 days is one playful line on the crew's own card while the spot it opened is open, and a win
  streak is one line on the crew's own result. No count is shown anywhere, nothing reaches a public page,
  and nobody is ranked by their worst days.
