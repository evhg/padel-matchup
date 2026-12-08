import type { Metadata } from "next";
import { getLocale, getTranslations } from "next-intl/server";
import { Footer, Header } from "@/components/Header";
import { DeleteAccount, type ProofDoors } from "@/components/DeleteAccount";
import { SameNameCard } from "@/components/SameNameCard";
import { MyMatches } from "@/components/MyMatches";
import { NoticeInbox } from "@/components/NoticeInbox";
import { MySettings } from "@/components/MySettings";
import { NameGate } from "@/components/NameGate";
import { canRestore, ReturningPlayer } from "@/components/ReturningPlayer";
import { getDb } from "@/db";
import { baseUrl, emailEnabled } from "@/lib/config";
import { getSessionPlayer, passkeyHandle, signedInByName } from "@/lib/session";
import { MyPhones } from "@/components/MyPhones";
import { MyHints } from "@/components/MyHints";
import { deviceHintsOf } from "@/lib/domain/deviceHints";
import { deviceHintMode } from "@/lib/deviceHint";
import { RememberPhone } from "@/components/RememberPhone";
import { mayRegister, passkeysOf } from "@/lib/domain/passkeys";
import { QUIET_FALLBACK_TZ } from "@/lib/domain/noticeKinds";
import { formatDayMonth } from "@/lib/dates";
import { nameOnly, personalTokenFor } from "@/actions/shared";
import { telegramBotId } from "@/lib/telegram/api";
import { clubStatus, listClubsClaimedBy } from "@/lib/domain/clubs";
import { countShipped, showsShipped } from "@/lib/feedback/store";
import { CoachCard } from "@/components/coach/CoachCard";
import { getCoachForActor } from "@/lib/domain/coaching";
import { MomentsStrip } from "@/components/MomentsStrip";
import { MyNumbers } from "@/components/MyNumbers";
import { WhenIPlay } from "@/components/WhenIPlay";
import { listWants } from "@/lib/domain/demand";
import { getVenues, playerHasEvents } from "@/lib/domain/queries";
import { inboxOf } from "@/lib/domain/notices";
import { PassportCard } from "@/components/PassportCard";
import Link from "next/link";
import { withClientMessages } from "@/i18n/withClientMessages";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations();
  return { title: t("me.title") };
}

type Props = { searchParams: Promise<{ telegram?: string }> };

async function MePage({ searchParams }: Props) {
  const db = await getDb();
  const [me, { telegram }] = await Promise.all([getSessionPlayer(db), searchParams]);
  // Back from Telegram: one line about how it went, nothing else changes.
  const note = telegram === "linked" ? "linked" : telegram === "invalid" ? "invalid" : null;

  if (!me) {
    const t = await getTranslations();
    // Most people arriving here signed out have played before (another phone, another browser):
    // the way back comes first, the first-time path second.
    const returning = canRestore();
    // Resolve async Server Components before returning host elements (<main>, <section>): in React 19,
    // a host element that suspends on a lazy Flight child replays without resetting nextHydratableInstance
    // and throws React error 418.
    const [header, returningCard, footer] = await Promise.all([Header({ minimal: true }), returning ? ReturningPlayer({}) : Promise.resolve(null), Footer({})]);
    return (
      <>
        {header}
        <main className="mx-auto flex w-full max-w-xl flex-col gap-4 px-4 pt-2">
          <h1 className="text-3xl font-extrabold tracking-tight">{t("me.title")}</h1>
          {note === "invalid" && <p className="rounded-2xl bg-danger-soft px-4 py-3 text-sm font-semibold text-danger">{t("telegram.invalid")}</p>}
          {returningCard && <section className="card">{returningCard}</section>}
          <NameGate title={t("me.firstTimeTitle")} autoFocus={!returning} />
        </main>
        {footer}
      </>
    );
  }

  // A session that came in by "That's me" and has proved nothing since gets no personal link, and none is minted for it (DECIDING rule 34).
  const [token, myClubs, t, asCoach, shipped] = await Promise.all([personalTokenFor(db, me), listClubsClaimedBy(db, me.id), getTranslations(), getCoachForActor(db, me.id), countShipped(db)]);
  // Sequential, not folded into the batch above: the pooler stalls on pipelined bursts (rule 8).
  const wants = (await listWants(db, me.id)).map((w) => ({ id: w.id, weekday: w.weekday, fromTime: w.fromTime, toTime: w.toTime, place: w.venueSlug ?? w.citySlug ?? "" }));
  // Their usual court, offered as the starting value: most people want to play where they already play.
  const lastVenue = (await getVenues(db, me.id))[0]?.name ?? null;
  // One bounded row: the settings block needs only the yes-or-no, not the list MyMatches fetches.
  const hasMatches = await playerHasEvents(db, me.id);
  // The inbox goes first while it has new notices: the header's bell ("2 new updates") lands on it, and
  // nobody reads the count as a count of matches (the owner, 12 October 2026). Read once, here.
  const inbox = await inboxOf(db, me.id);
  const inboxCard = await NoticeInbox({ inbox });
  // "Phones that remember you" (DECIDING rule 39): one read down `passkeys_player_idx`, then a label, two
  // dates and an opaque handle each; the credential id never leaves the server. This browser may save
  // one, and remove one, unless its session came in by name. With no passkey yet, the offer is the
  // match page's quiet card, "Not now" included; with one, the list and a small "Also remember this phone".
  const locale = await getLocale();
  const tz = me.quietTz ?? QUIET_FALLBACK_TZ;
  const phones = (await passkeysOf(db, me.id)).map((p) => ({ handle: passkeyHandle(me.id, p.id), label: p.label, saved: formatDayMonth(p.createdAt, tz, locale), used: p.lastUsedAt ? formatDayMonth(p.lastUsedAt, tz, locale) : null }));
  const canSavePasskey = mayRegister({ playerId: me.id, byName: await signedInByName(me.id) }, me);
  // "Phones we recognise" (device hints, the owner's decision of 28 October 2026): one read down
  // `device_hints_player_idx`, three rows at most, then a label and two days each; never the key.
  const hints = (await deviceHintsOf(db, me.id)).map((h) => ({ id: h.id, label: h.label, first: formatDayMonth(h.createdAt, tz, locale), last: formatDayMonth(h.lastSeenAt, tz, locale) }));
  // A session by name that proved nothing (DECIDING rule 34): two cookie reads, no database read. It may not
  // delete the account (the owner, 28 October 2026), and it sees "Don't recognise my phones" locked (rule 40);
  // both lines name the doors on this page that prove it. The mark itself is on the row the page already
  // holds, and while the deployment keeps keys the switch shows with no phone too, so the player can always object.
  const byNameOnly = await nameOnly(me);
  const proofDoors: ProofDoors = emailEnabled() && telegramBotId() ? "both" : emailEnabled() ? "email" : telegramBotId() ? "telegram" : "other";
  // Resolve every async Server Component before returning <main> so no lazy Flight reference ($L…) sits
  // inside a host element's children: when hydration met <main> before MyMatches's Flight row arrived,
  // React 19 replayed <main> without resetting nextHydratableInstance, met <h1> and threw error 418.
  // Sequential to keep the pooler free of pipelined bursts (rule 8).
  const header = await Header({ current: "play" });
  const coachCard = asCoach ? await CoachCard({ db, coach: asCoach.coach }) : null;
  const myMatches = await MyMatches({ player: me, first: inbox.unread > 0 ? inboxCard : null });
  const sameNameCard = await SameNameCard({ db, player: me });
  const momentsStrip = await MomentsStrip({ db, playerId: me.id });
  const myNumbers = await MyNumbers({ db, playerId: me.id });
  const mySettings = await MySettings({ player: me, personalToken: token, hasMatches, signOut: true });
  const footer = await Footer({ signedInVia: me.telegramId ? "telegram" : "none", shipped: showsShipped(shipped) ? shipped : undefined });
  return (
    <>
      {/* The doors belong here too: this screen used to be a room with only the logo to leave by, so a coach who landed on it lost their book. */}
      {header}
      <main className="mx-auto flex w-full max-w-xl flex-col gap-5 px-4 pt-2">
        {note === "linked" && <p className="rounded-2xl bg-ok-soft px-4 py-3 text-sm font-semibold text-ok">✓ {t("telegram.justLinked")}</p>}
        {note === "invalid" && <p className="rounded-2xl bg-danger-soft px-4 py-3 text-sm font-semibold text-danger">{t("telegram.invalid")}</p>}
        {coachCard}
        {myMatches}
        {inbox.unread === 0 && inboxCard}
        {sameNameCard}
        {/* The card stays mounted with `offer` false once the record has a passkey, so the save's own
            confirmation outlives the render that the action's cookie change brings. */}
        {canSavePasskey && <RememberPhone offer={phones.length === 0} where="me" />}
        {momentsStrip}
        {myNumbers}
        {/* The screen is the inbox, the matches and "New match"; everything you set is behind one line, in the
            order it always had (the owner, 9 November 2026: "Tidy both"). `e2e/player-states.mjs` reads that
            order inside the fold. Open on the way back from Telegram, whose sign-in lives in here. */}
        <details className="group" data-testid="me-settings" open={note !== null}>
          <summary className="card flex cursor-pointer list-none items-center justify-between gap-3">
            <span className="min-w-0">
              <span className="block text-lg font-extrabold">{t("me.settings")}</span>
              <span className="block truncate text-xs text-muted">{t("me.settingsSummary")}</span>
            </span>
            <span className="shrink-0 text-faint transition group-open:rotate-180" aria-hidden>
              ⌄
            </span>
          </summary>
          <div className="mt-5 flex flex-col gap-5" data-testid="me-settings-body">
        <MyPhones rows={phones} canSave={canSavePasskey} />
        <MyHints rows={hints} off={Boolean(me.hintsOff)} locked={byNameOnly} doors={proofDoors} enabled={deviceHintMode() !== "off"} />
        <WhenIPlay initial={wants} suggestedPlace={lastVenue} />
        <PassportCard publicOn={me.publicProfile} slug={me.publicSlug} base={baseUrl()} byName={byNameOnly ? proofDoors : null} />
        {myClubs.length > 0 && (
          <section className="card">
            <h2 className="text-lg font-extrabold">{t("club.yourClubs")}</h2>
            <p className="mt-1 text-xs text-muted">{t("club.yourClubsHelp")}</p>
            <ul className="mt-3 flex flex-col gap-2">
              {myClubs.map((c) => {
                const status = clubStatus(c);
                return (
                  <li key={c.slug} className="flex items-center justify-between gap-3 rounded-2xl bg-card px-4 py-3">
                    <div className="min-w-0">
                      <div className="truncate font-bold">{c.name}</div>
                      <div className="text-xs text-muted">{status === "live" ? `✓ ${t("club.statusLive")}` : status === "rejected" ? t("club.statusRejected") : `⏳ ${t("club.statusPending")}`}</div>
                    </div>
                    <Link href={`/v/${c.slug}/manage/${c.manageToken}`} prefetch={false} className="btn-ghost btn-sm">
                      {t("common.edit")}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </section>
        )}
        {/* No "do you coach?" here, and no door for a club or an organiser either. This screen is a
            player's matches; the stakeholders have their own front doors on the landing page, and
            asking a player to become something else is not what they came for. */}
        {mySettings}
        {/* Last on the page, always: the one action that cannot be undone. */}
        <DeleteAccount byName={byNameOnly ? proofDoors : null} />
          </div>
        </details>
      </main>
      {footer}
    </>
  );
}

export default withClientMessages(["common", "creator", "errors", "event", "homescreen", "identity", "level", "me", "notices", "passport", "push", "ranking", "share", "telegram", "want"], MePage);
