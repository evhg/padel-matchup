import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import ts from "typescript";
import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { eq } from "drizzle-orm";
import type { Db } from "@/db";
import { coaches, events, players } from "@/db/schema";
import { mcpToolNames } from "@/lib/api/mcp";
import { openapiDocument } from "@/lib/api/openapi";
import { boardToPublic, clubToPublic, coachToPublic, groupToPublic, matchToPublic, seriesPageToPublic, seriesToPublic } from "@/lib/api/serialize";
import { claimClub, decideClub, getClubWithCache } from "@/lib/domain/clubs";
import { createCoach, presetHours } from "@/lib/domain/coaching";
import { createEvent } from "@/lib/domain/events";
import { createGroup, getGroupDetail } from "@/lib/domain/groups";
import { getOrCreatePersonalToken } from "@/lib/domain/identity";
import { createPlayer } from "@/lib/domain/players";
import { getEventByCode } from "@/lib/domain/queries";
import { createSeriesFromEvent, seriesPage } from "@/lib/domain/series";
import { reserveSlot } from "@/lib/domain/slots";
import { getVenueBoard, venueSlug } from "@/lib/domain/venueBoard";
import { freezeClock } from "./helpers/clock";
import { createTestDb, DAY } from "./helpers/db";

/**
 * The rules AGENTS.md lists, checked by a machine instead of a reviewer: every public API route is
 * documented, every MCP tool is named on every surface that lists tools, and the public shapes carry
 * first names and levels only.
 */

/** Tuesday 8 September 2026, 16:00 in Phuket. */
const NOW = new Date("2026-09-08T09:00:00Z");
freezeClock(NOW);
const BASE = "https://kicksma.sh";
const root = (...p: string[]) => path.resolve(process.cwd(), ...p);

function routeFiles(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? routeFiles(path.join(dir, e.name)) : e.name === "route.ts" ? [path.join(dir, e.name)] : []));
}

function sourceFiles(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? sourceFiles(path.join(dir, e.name)) : e.name.endsWith(".ts") || e.name.endsWith(".tsx") ? [path.join(dir, e.name)] : [],
  );
}

describe("the public API is documented", () => {
  it("every route under src/app/api/v1 is an OpenAPI path, and every OpenAPI path is a route", () => {
    const dir = root("src/app/api/v1");
    const routes = routeFiles(dir)
      .map((f) => "/api/v1/" + path.relative(dir, path.dirname(f)).split(path.sep).map((seg) => seg.replace(/^\[(.+)\]$/, "{$1}")).join("/"))
      .sort();
    const documented = Object.keys(openapiDocument(BASE).paths).sort();
    expect(routes).toEqual(documented);
  });
});

describe("every surface that lists MCP tools lists all of them", () => {
  const surfaces = ["skills/kicksmash/SKILL.md", "src/app/developers/page.tsx", "docs/launch/directories.md"];
  for (const file of surfaces) {
    it(file, () => {
      const text = readFileSync(root(file), "utf8");
      const missing = mcpToolNames().filter((name) => !text.includes(name));
      expect(missing).toEqual([]);
    });
  }
});

describe("public shapes", () => {
  let db: Db;
  let close: () => Promise<void>;
  beforeAll(async () => ({ db, close } = await createTestDb()));
  afterAll(() => close());

  it("carry first names and levels, never an email, a phone, a token, a manage code or a payment id", async () => {
    // Every secret the rows can carry, each with a value that cannot appear by accident.
    const secret: Record<string, string> = {
      organizerEmail: "leak-organizer@example.com",
      organizerPhone: "+66 800 000 001",
      recoveryEmail: "leak-recovery@example.com",
      previousToken: "LEAKPREVTOKEN",
      telegramId: "424242424",
      discordId: "99999999999",
      guestEmail: "leak-guest@example.com",
      guestPhone: "+66 800 000 002",
      payNote: "PromptPay 0800000003 LEAK",
      coachEmail: "leak-coach@example.com",
      coachPhone: "+66 800 000 005",
      promptpay: "0800000004",
      payLink: "https://pay.example/LEAK-LINK",
      coachInvite: "LEAKINV",
    };

    const org = await createPlayer(db, { displayName: "Org", locale: "en", email: secret.organizerEmail, phone: secret.organizerPhone });
    secret.personalToken = await getOrCreatePersonalToken(db, org.id);
    await db.update(players).set({ recoveryEmail: secret.recoveryEmail, previousToken: secret.previousToken, telegramId: Number(secret.telegramId), discordId: secret.discordId }).where(eq(players.id, org.id));

    const ev = await createEvent(db, { creatorPlayerId: org.id, type: "match", startsAt: new Date(NOW.getTime() + 2 * DAY), tz: "Asia/Bangkok", venueName: "Leak Padel Club", whenFull: "waitlist", publicListing: true, cost: "400 THB", payNote: secret.payNote, bookingUrl: "https://playtomic.io/leak" });
    secret.manageCode = ev.manageCode;
    const { slot } = await reserveSlot(db, { eventId: ev.id, actorPlayerId: org.id, name: "Guest", email: secret.guestEmail, phone: secret.guestPhone, now: NOW });
    if (slot.inviteCode) secret.inviteCode = slot.inviteCode;
    const detail = await getEventByCode(db, ev.code);
    expect(detail).not.toBeNull();
    // The fixture bites: the private detail does carry the secrets the public shape must drop.
    expect(JSON.stringify(detail)).toContain(secret.guestEmail);

    const group = await createGroup(db, { name: "Leak crew", creatorPlayerId: org.id, tz: "Asia/Bangkok", venueName: "Leak Padel Club", memberIds: [org.id] });

    const coachPlayer = await createPlayer(db, { displayName: "Coach", locale: "en", email: secret.coachEmail, phone: secret.coachPhone });
    const coach = await createCoach(db, { playerId: coachPlayer.id, displayName: "Coach", clubNames: "Leak Padel Club", tz: "Asia/Bangkok", hours: presetHours("both") });
    await db.update(coaches).set({ promptpayId: secret.promptpay, payLink: secret.payLink, inviteCode: secret.coachInvite }).where(eq(coaches.id, coach.id));
    const [coachRow] = await db.select().from(coaches).where(eq(coaches.id, coach.id));

    const club = await claimClub(db, { name: "Leak Padel Club", playerId: org.id, tz: "Asia/Bangkok", website: "https://leak.example", bookingUrl: "https://playtomic.io/leak" });
    secret.manageToken = club.manageToken;
    await decideClub(db, club.slug, true, NOW);

    // A finished tournament becomes a series; its rows copy the event's fields, the payment note among them.
    const open = await createEvent(db, { creatorPlayerId: org.id, type: "tournament", capacity: 8, startsAt: new Date(NOW.getTime() - 90 * 60 * 1000), tz: "Asia/Bangkok", venueName: "Leak Padel Club", whenFull: "waitlist", cost: "500 THB", payNote: secret.payNote });
    await db.update(events).set({ status: "past", standings: [] }).where(eq(events.id, open.id));
    const { series, next } = await createSeriesFromEvent(db, { eventId: open.id, organizerPlayerId: org.id, name: "Leak Open", every: "week", now: NOW });

    const board = await getVenueBoard(db, venueSlug("Leak Padel Club")!, NOW);
    expect(board).not.toBeNull();

    const shapes: Record<string, unknown> = {
      match: matchToPublic(detail!, BASE),
      board: boardToPublic(board!, BASE),
      group: groupToPublic(await getGroupDetail(db, group, NOW), BASE),
      coach: coachToPublic(coachRow, BASE, { city: "phuket", slots: [new Date(NOW.getTime() + DAY)] }),
      club: clubToPublic((await getClubWithCache(db, club.slug))!, BASE),
      series: seriesToPublic(series, next, BASE, "Org"),
      seriesPage: seriesPageToPublic(await seriesPage(db, series, NOW), BASE),
    };
    for (const [shape, value] of Object.entries(shapes)) {
      const text = JSON.stringify(value);
      const leaked = Object.entries(secret).filter(([, v]) => text.includes(v)).map(([k]) => `${shape} carries ${k}`);
      expect(leaked).toEqual([]);
    }
  });
});

/**
 * Rule 1, checked by a machine instead of by CI twenty minutes later.
 *
 * PGlite takes a JS Date interpolated into a raw `sql` template and does the right thing.
 * postgres-js — production, and the second unit run in CI — throws "The 'string' argument must be of
 * type string... Received an instance of Date", and the query fails at runtime. So the local gate goes
 * green, the pull request goes red, and the fix costs a CI round.
 *
 * Column references (`${lessons.startsAt}`) are how a template names a column and are fine. What is
 * not fine is a bare value that holds a time: `${now}`, `${since}`, `${cutoff}`.
 */
describe("no Date reaches a raw sql template", () => {
  const TIMEY = /^(now|today|since|until|from|to|cutoff|deadline|.*[Aa]t|.*Date|.*Time|.*Stamp)$/;

  it("a directory card's price slot holds a price or nothing at all", () => {
    // Two goes at this slot went out wrong. First it fell back to the lesson length, which the line
    // under it already carries, so the card said "60-minute lessons" twice. Then it fell back to
    // "Price on their page" for coaches whose page had no price either, which sent a reader in a
    // circle — the thing a student walk quit on. It renders a number now, or nothing.
    const src = readFileSync(root("src/components/coach/CoachListCard.tsx"), "utf8");
    const from = src.indexOf("coach.priceFrom != null ?");
    expect(from).toBeGreaterThan(0);
    const slot = src.slice(from, src.indexOf("</div>", from));
    expect(slot).toContain("cardFrom");
    expect(slot).toContain("cardFromPackage");
    expect(slot).not.toContain("page.lesson");
    expect(slot).not.toContain("cardAskPrice");
    // The empty case must be nothing rendered, not another sentence.
    expect(slot).toContain(": null}");
  });

  it("every interpolation inside sql`…` is a column or a plain value, never a time", () => {
    const offenders: string[] = [];
    for (const file of sourceFiles(root("src"))) {
      const text = readFileSync(file, "utf8");
      // Every sql`…` template in the file, non-greedy to the first unescaped backtick.
      for (const m of text.matchAll(/\bsql(?:<[^>]*>)?`([^`]*)`/g)) {
        for (const [, expr] of m[1].matchAll(/\$\{([^}]*)\}/g)) {
          const name = expr.trim();
          // A column reference carries a dot; a call or an expression is somebody else's problem.
          if (name.includes(".") || name.includes("(")) continue;
          if (TIMEY.test(name)) offenders.push(`${path.relative(root("."), file)}: \${${name}}`);
        }
      }
    }
    expect(offenders).toEqual([]);
  });
});

/**
 * A counter or an error report nobody waits for is one a serverless function may never finish.
 *
 * `void bumpMetric(…)` and `void reportError(…)` let the response go with the write still in flight,
 * and Vercel may freeze the instance the moment the response is sent: the page view, the API call or
 * the production error is simply not counted. `later()` in `src/lib/later.ts` hands the work to
 * `after()`, and a cron route, which is its own request, awaits it.
 *
 * The first form of this check knew two names only, and seven floating counters stood beside it under
 * other names until 15 October 2026: `void count(…)` in the Telegram, WhatsApp and LINE clients and
 * `void countDiscord()`. Any name with count, bump, record or report in it is held to the rule now.
 */
const FLOATING = /\bvoid\s+\w*(count|bump|record|report)\w*\s*\(/i;
describe("work that must outlive the response is handed to after()", () => {
  it("knows the floating forms by any name, and lets later() and a plain void pass", () => {
    for (const line of ["    void count(\"telegram_sent\");", "void countDiscord();", "void bumpMetric(db, k)", "void reportError(\"server\", e)", "void recordFact(db, f)", "  void doBump()"]) expect(FLOATING.test(line), line).toBe(true);
    for (const line of ["void later(() => reportError(\"server\", e));", "await count(\"telegram_sent\");", "void router.refresh();", "void navigator.serviceWorker.register(url);"]) expect(FLOATING.test(line), line).toBe(false);
  });

  it("no counter or error report in src is left floating with void", () => {
    const offenders: string[] = [];
    for (const file of sourceFiles(root("src"))) {
      const lines = readFileSync(file, "utf8").split("\n");
      lines.forEach((line, i) => {
        if (FLOATING.test(line)) offenders.push(`${path.relative(root("."), file)}:${i + 1}`);
      });
    }
    expect(offenders).toEqual([]);
  });

  it("a page's render hands its counters to countAfter, so they share the layout's one statement", () => {
    // docs/OPERATING.md: a page render's counters go in one statement after the answer (`countAfter` in
    // src/lib/countLater.ts). A page that wrote its own (`card_views`, until 28 October 2026) made a second
    // upsert beside the layout's `pageviews` on every view.
    const offenders = sourceFiles(root("src/app"))
      .filter((f) => /[\\/](page|layout)\.tsx$/.test(f) && /\bbumpMetrics?\(/.test(readFileSync(f, "utf8")))
      .map((f) => path.relative(root("."), f));
    expect(offenders).toEqual([]);
  });

  it("the cron jobs report every error they record, and none waits behind the proposals sweep", () => {
    for (const route of ["src/app/api/cron/hourly/route.ts", "src/app/api/cron/push/route.ts"]) {
      const lines = readFileSync(root(route), "utf8").split("\n");
      const report = lines.findIndex((l) => l.includes("if (summary.errors.length) await reportError("));
      expect(report, route).toBeGreaterThan(0);
      // An error pushed after the run's report reaches the response and never the error store,
      // unless the line above it reports that error on its own.
      const unreported = lines.slice(report + 1).flatMap((l, i) => (l.includes("summary.errors.push(") && !lines[report + i].includes("await reportError(") ? [`${route}:${report + i + 2}`] : []));
      expect(unreported).toEqual([]);
    }
    // The sweep can make five model calls of up to 20 s each in a 60-second job. A report behind it is
    // lost with the whole run when Vercel stops the job there.
    const hourly = readFileSync(root("src/app/api/cron/hourly/route.ts"), "utf8");
    expect(hourly.indexOf("if (summary.errors.length) await reportError(")).toBeLessThan(hourly.indexOf("await sweepProposals("));
  });
});

/**
 * The plain match link is opened by first-time players on old phones too: an iPhone 6s, 7 or first SE
 * stops at iOS 15, and Safari before 16 has no `HTMLFormElement.requestSubmit`. The fixed Join's second
 * tap called it, so there it threw and joined nobody (review, 15 October 2026). A form is sent by a click
 * on its own submit button (`sendForm` in src/components/joinBus.ts); Next.js polyfills neither.
 */
describe("the browser code runs on Safari 15", () => {
  it("no requestSubmit call in src", () => {
    const offenders: string[] = [];
    for (const file of sourceFiles(root("src"))) {
      readFileSync(file, "utf8")
        .split("\n")
        .forEach((line, i) => {
          if (/\.requestSubmit\s*\(/.test(line) && !/^\s*(\*|\/\/)/.test(line)) offenders.push(`${path.relative(root("."), file)}:${i + 1}`);
        });
    }
    expect(offenders).toEqual([]);
  });
});

/**
 * React error 418 on /me (closed on 8 December 2026): in React 19, when a host element (<main>,
 * <section>, <div>) directly holds an unawaited async Server Component as a JSX child, Flight emits
 * a lazy element ("$L…") inside that host element's children array. If hydration reaches <main>
 * before that Flight row arrives (MyMatches always finished last), <main> suspends and React's
 * replayBeginWork replays <main> without resetting nextHydratableInstance — meeting <h1> and
 * throwing error 418. Resolving async Server Components before returning host elements keeps the
 * whole subtree in one Flight chunk with zero lazy children inside <main>.
 */
function asyncServerComponentNames(): Set<string> {
  const names = new Set<string>();
  for (const file of sourceFiles(root("src/components"))) {
    const text = readFileSync(file, "utf8");
    for (const m of text.matchAll(/\bexport\s+async\s+function\s+([A-Z]\w*)\b/g)) names.add(m[1]);
  }
  return names;
}

function asyncJsxInsideHost(source: string, asyncNames: ReadonlySet<string>): string[] {
  const sf = ts.createSourceFile("check.tsx", source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  const found: string[] = [];
  const tagOf = (tag: ts.JsxTagNameExpression): string | null => (ts.isIdentifier(tag) ? tag.text : null);
  const visit = (node: ts.Node, inHost: boolean) => {
    if (ts.isJsxElement(node)) {
      const name = tagOf(node.openingElement.tagName);
      if (inHost && name && asyncNames.has(name)) found.push(name);
      const isHost = Boolean(name && /^[a-z]/.test(name));
      for (const child of node.children) visit(child, inHost || isHost);
      return;
    }
    if (ts.isJsxSelfClosingElement(node)) {
      const name = tagOf(node.tagName);
      if (inHost && name && asyncNames.has(name)) found.push(name);
      return;
    }
    ts.forEachChild(node, (c) => visit(c, inHost));
  };
  visit(sf, false);
  return found;
}

describe("no page or component renders an unawaited async Server Component inside a host element", () => {
  const asyncNames = asyncServerComponentNames();

  it("catches an unawaited async component inside <main> and passes when awaited", () => {
    expect(asyncNames.has("MyMatches")).toBe(true);
    expect(asyncJsxInsideHost("export default async function P() { return <main><MyMatches /></main>; }", asyncNames)).toEqual(["MyMatches"]);
    expect(asyncJsxInsideHost("export default async function P() { const m = await MyMatches(); return <main>{m}</main>; }", asyncNames)).toEqual([]);
  });

  it("holds across every .tsx file in src/app and src/components", () => {
    const offenders: string[] = [];
    for (const dir of [root("src/app"), root("src/components")]) {
      for (const file of sourceFiles(dir)) {
        if (!file.endsWith(".tsx")) continue;
        const hits = asyncJsxInsideHost(readFileSync(file, "utf8"), asyncNames);
        if (hits.length > 0) offenders.push(`${path.relative(root("."), file)}: ${hits.join(", ")}`);
      }
    }
    expect(offenders).toEqual([]);
  });
});
