import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { getLocale, getTranslations } from "next-intl/server";
import { Footer, Header } from "@/components/Header";
import { ShareButtons } from "@/components/ShareSheet";
import { AutoRefresh } from "@/components/tournament/AutoRefresh";
import { ClaimCard } from "@/components/tournament/ClaimCard";
import { DrawView } from "@/components/tournament/DrawView";
import { EnterForm } from "@/components/tournament/EnterForm";
import { PasskeyAutofill } from "@/components/PasskeyAutofill";
import { pageSignInOptions } from "@/lib/passkeys/page";
import { MyMatches } from "@/components/tournament/MyMatches";
import { OrderOfPlay } from "@/components/tournament/OrderOfPlay";
import { WithdrawButton } from "@/components/tournament/WithdrawButton";
import { getDb } from "@/db";
import { baseUrl, shortHost } from "@/lib/config";
import { competitionDraws } from "@/lib/domain/competitionDraw";
import { isDayOfPlay, orderOfPlay } from "@/lib/domain/competitionSchedule";
import { competitionPage, entriesOf, getCompetition, isOrganizer, pairByClaimToken, pairSummary, enterShown, withdrawRefusal } from "@/lib/domain/competitions";
import { localeAlternates } from "@/lib/seo";
import { getSessionPlayer } from "@/lib/session";
import { bandLabel, dayRange } from "@/lib/tournamentText";
import { withClientMessages } from "@/i18n/withClientMessages";
import { jsonLdHtml } from "@/lib/jsonLd";

export const dynamic = "force-dynamic";
type Props = { params: Promise<{ slug: string }>; searchParams: Promise<{ claim?: string; claimed?: string }> };

const SLUG = /^[a-z0-9][a-z0-9-]{0,59}$/;

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  if (!SLUG.test(slug)) return {};
  const db = await getDb();
  const c = await getCompetition(db, slug);
  if (!c) return {};
  const [t, locale] = await Promise.all([getTranslations(), getLocale()]);
  const title = t("tournament.metaTitle", { name: c.name });
  const description = t("tournament.metaDescription");
  return { title, description, alternates: localeAlternates(`/t/${slug}`, locale), openGraph: { title, description, type: "website", url: `${baseUrl()}/t/${slug}` } };
}

/** The poster: the days and the place, the categories with who is in, the door to enter, the waiting list. */
async function TournamentPage({ params, searchParams }: Props) {
  const { slug } = await params;
  if (!SLUG.test(slug)) notFound();
  const sp = await searchParams;
  const db = await getDb();
  const c = await getCompetition(db, slug);
  if (!c) notFound();
  const [t, locale, me, page] = await Promise.all([getTranslations(), getLocale(), getSessionPlayer(db), competitionPage(db, c)]);
  const mine = me ? await entriesOf(db, c.id, me.id) : [];
  const draws = await competitionDraws(
    db,
    c.id,
    page.categories.map((k) => k.category).filter((k) => k.drawStatus === "published" || k.drawStatus === "done"),
  );
  const myPairIds = new Set(mine.map((e) => e.id));
  const play = draws.size > 0 ? await orderOfPlay(db, c.id) : [];
  // During the days of play the page asks again every minute: the tables and the brackets move with the scores.
  const live = play.length > 0 && isDayOfPlay(c);
  const claim = sp.claim ? await pairByClaimToken(db, sp.claim) : null;
  // The passkey above the keyboard in the player's own name (the owner, 28 October 2026): "Your name" of an
  // entry while entries are open, and the partner's own name on the claim card. The page's own challenge,
  // for a browser that knows nobody; no read, no call (src/lib/passkeys/page.ts).
  const autofill = !me && (c.status === "open" || Boolean(claim)) ? pageSignInOptions() : null;
  const claimedPair = sp.claimed && me ? await pairSummary(db, sp.claimed) : null;
  const claimed = claimedPair && claimedPair.p2PlayerId === me?.id ? claimedPair : null;
  const organizer = isOrganizer(c, me?.id);
  const url = `${baseUrl()}/t/${c.slug}`;
  const days = dayRange(c.startsOn, c.endsOn, locale);
  const byId = new Map(page.categories.flatMap((k) => [...k.entered, ...k.waiting].map((p) => [p.id, { pair: p, category: k.category }] as const)));
  // The weekend is over when every published draw has its champions: the page then leads with them.
  const champions = [...draws.values()].filter((v) => v.champion).map((v) => ({ category: v.category.name, name: v.champion!.name, consolation: v.consolationWinner?.name ?? null }));
  const finished = draws.size > 0 && champions.length === draws.size;
  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "SportsEvent",
    name: c.name,
    sport: "Padel",
    url,
    startDate: c.startsOn,
    endDate: c.endsOn,
    eventStatus: "https://schema.org/EventScheduled",
    eventAttendanceMode: "https://schema.org/OfflineEventAttendanceMode",
    organizer: { "@type": "Person", name: page.organizerName },
    ...(c.venueName ? { location: { "@type": "Place", name: c.venueName } } : {}),
  };
  const [myMatchesEl, orderOfPlayEl, drawPairs] = await Promise.all([
    draws.size > 0 && myPairIds.size > 0 ? MyMatches({ draws, myPairIds, slug: c.slug, tz: c.tz }) : Promise.resolve(null),
    play.length > 0 ? OrderOfPlay({ rows: play, tz: c.tz, myPairIds: [...myPairIds] }) : Promise.resolve(null),
    Promise.all(
      page.categories.map(async ({ category }) => {
        const view = draws.get(category.id);
        return [category.id, view ? await DrawView({ view, slug: c.slug, tz: c.tz }) : null] as const;
      }),
    ),
  ]);
  const drawEls = new Map(drawPairs);
  return (
    <>
      <Header />
      <main className="mx-auto flex w-full max-w-xl flex-col gap-4 px-4 pt-2 pb-12">
        <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: jsonLdHtml(jsonLd) }} />
        {live && <AutoRefresh seconds={60} />}
        <section className="card">
          <span className="chip-muted">{t("tournament.eyebrow")}</span>
          <h1 className="mt-3 text-3xl font-extrabold leading-tight tracking-tight">{c.name}</h1>
          <p className="mt-1 font-semibold">
            {days}
            {c.venueName ? ` · ${t("tournament.at", { venue: c.venueName })}` : ""}
          </p>
          <p className="mt-1 text-sm text-muted">{t("tournament.by", { name: page.organizerName })}</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <span className={`chip-muted ${c.status === "open" ? "text-ok" : ""}`} data-testid="status-chip">
              {finished ? t("tournament.statusFinished") : c.status === "open" ? t("tournament.statusOpen") : t("tournament.statusClosed")}
            </span>
          </div>
          {c.entryNote && (
            <p className="mt-3 text-sm">
              <span className="font-bold">{t("tournament.entryFee")}:</span> {c.entryNote}
            </p>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            {organizer && (
              <Link href={`/t/${c.slug}/manage`} prefetch={false} className="btn-ghost btn-sm" data-testid="manage-link">
                {t("tournament.manage")}
              </Link>
            )}
            {play.length > 0 && (
              <Link href={`/t/${c.slug}/tv`} prefetch={false} className="btn-ghost btn-sm" data-testid="tv-link">
                {t("tournament.tvOpen")}
              </Link>
            )}
            {play.length > 0 && (
              <a href={`/t/${c.slug}/results.csv`} className="btn-ghost btn-sm" data-testid="results-link">
                {t("tournament.resultsFile")}
              </a>
            )}
            {c.seriesTag && (
              <Link href={`/t/series/${encodeURIComponent(c.seriesTag)}`} prefetch={false} className="btn-ghost btn-sm" data-testid="ranking-link">
                {t("tournament.ranking")}
              </Link>
            )}
          </div>
        </section>

        {claimed && (
          <section className="card" data-testid="claim-card">
            <p className="font-bold text-ok">{t("tournament.claimed", { category: claimed.categoryName, p1: claimed.p1Name })}</p>
          </section>
        )}
        {sp.claim &&
          (claim ? (
            <ClaimCard slug={c.slug} token={sp.claim} p1Name={claim.p1Name} categoryName={claim.categoryName} hasIdentity={Boolean(me)} own={me?.id === claim.p1PlayerId} />
          ) : (
            <section className="card" data-testid="claim-card">
              <p className="font-bold">{t("tournament.claimGone")}</p>
            </section>
          ))}

        {champions.length > 0 && (
          <section className="card" data-testid="champions">
            <h2 className="text-lg font-extrabold">{t("tournament.champion")}</h2>
            <ul className="mt-2 flex flex-col gap-1">
              {champions.map((ch) => (
                <li key={ch.category}>
                  <span className="text-muted">{ch.category}:</span> <span className="font-extrabold">{ch.name}</span>
                  {ch.consolation && (
                    <span className="block text-sm text-muted">
                      {t("tournament.consolationWinner")}: {ch.consolation}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </section>
        )}
        {myMatchesEl}
        {mine.length > 0 && (
          <section className="card" data-testid="my-entries">
            <h2 className="text-lg font-extrabold">{t("tournament.yourEntries")}</h2>
            <ul className="mt-2 flex flex-col divide-y divide-line">
              {mine.map((e) => {
                const v = byId.get(e.id);
                if (!v) return null;
                const partner = v.pair.p1.id === me?.id ? v.pair.p2 : v.pair.p1;
                return (
                  <li key={e.id} className="flex flex-col gap-2 py-3">
                    <div className="flex items-center gap-3">
                      <div className="min-w-0 flex-1">
                        <div className="truncate font-semibold">
                          {v.category.name} · {partner.name}
                        </div>
                        <div className="text-sm text-muted">{e.status === "waiting" ? `${t("tournament.waiting")} · #${e.position}` : t("tournament.entered", { category: v.category.name })}</div>
                      </div>
                      {/* Gone once the category's draw is done or the last day has passed: the server refuses it then too. */}
                      {!withdrawRefusal(c, v.category, new Date()) && <WithdrawButton slug={c.slug} pairId={e.id} spotGoesOn={e.status !== "waiting" && (page.categories.find((k) => k.category.id === v.category.id)?.waiting.length ?? 0) > 0} />}
                    </div>
                    {e.claimToken && e.p1PlayerId === me?.id && (
                      <div className="flex flex-col gap-2 text-xs">
                        <div>
                          <span className="font-bold">{t("tournament.claimLink")}:</span> <span className="break-all text-muted">{`${baseUrl()}/t/${c.slug}?claim=${e.claimToken}`}</span>
                        </div>
                        {/* Sent where the partner already is: one tap to WhatsApp or Telegram, not copy and switch apps. */}
                        <ShareButtons url={`${baseUrl()}/t/${c.slug}?claim=${e.claimToken}`} text={t("tournament.partnerShareText", { category: v.category.name })} size="sm" />
                      </div>
                    )}
                  </li>
                );
              })}
            </ul>
          </section>
        )}

        {orderOfPlayEl}

        {page.categories.length === 0 ? (
          <section className="card">
            <h2 className="text-lg font-extrabold">{t("tournament.categories")}</h2>
            <p className="mt-2 text-sm text-muted">{t("tournament.categoriesNone")}</p>
          </section>
        ) : (
          page.categories.map(({ category, entered, waiting }) => {
            const band = bandLabel(category.levelMin, category.levelMax);
            const full = entered.length >= category.maxPairs;
            return (
              <section key={category.id} className="card" data-testid={`category-${category.id}`}>
                <h2 className="text-lg font-extrabold">{category.name}</h2>
                <div className="mt-1 flex flex-wrap gap-2 text-sm">
                  {band && <span className="chip-muted">{band}</span>}
                  <span className="chip-muted">{t("tournament.pairsOf", { count: entered.length, max: category.maxPairs })}</span>
                </div>
                {entered.length === 0 ? (
                  <p className="mt-3 text-sm text-muted">{t("tournament.noPairs")}</p>
                ) : (
                  <ol className="mt-3 flex flex-col gap-1 text-sm">
                    {entered.map((p, i) => (
                      <li key={p.id} className="flex gap-2">
                        <span className="w-6 shrink-0 text-right text-faint">{i + 1}.</span>
                        <span className="min-w-0 truncate font-semibold">
                          {p.p1.name} & {p.p2.name}
                          {!p.claimed && <span className="ml-1 font-normal text-faint">({t("tournament.unclaimed")})</span>}
                        </span>
                      </li>
                    ))}
                  </ol>
                )}
                {waiting.length > 0 && (
                  <div className="mt-3">
                    <div className="text-sm font-bold">{t("tournament.waiting")}</div>
                    <ol className="mt-1 flex flex-col gap-1 text-sm text-muted">
                      {waiting.map((p, i) => (
                        <li key={p.id} className="flex gap-2">
                          <span className="w-6 shrink-0 text-right">{i + 1}.</span>
                          <span className="min-w-0 truncate">
                            {p.p1.name} & {p.p2.name}
                          </span>
                        </li>
                      ))}
                    </ol>
                  </div>
                )}
                {c.status === "open" && category.drawStatus === "none" && <EnterForm slug={c.slug} categoryId={category.id} categoryName={category.name} hasIdentity={Boolean(me)} full={full} alreadyIn={!enterShown(c, category, mine)} />}
                {drawEls.get(category.id)}
              </section>
            );
          })
        )}

        <section className="card">
          <h2 className="text-lg font-extrabold">{t("tournament.share")}</h2>
          <p className="mt-1 text-sm text-muted">{t("tournament.shareHelp")}</p>
          <div className="mt-2 mb-3 truncate text-sm font-semibold text-muted">
            {shortHost()}/t/{c.slug}
          </div>
          <ShareButtons url={url} text={`${c.name} · ${days}${c.venueName ? ` · ${c.venueName}` : ""}`} />
        </section>
      </main>
      {autofill && <PasskeyAutofill options={autofill} />}
      <Footer />
    </>
  );
}

export default withClientMessages(["common", "event", "identity", "share", "tournament"], TournamentPage);
