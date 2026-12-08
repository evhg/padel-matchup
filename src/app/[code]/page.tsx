import type { Metadata } from "next";
import { cache } from "react";
import { detectPlatform, madeToShare, platformById } from "@/lib/booking/platforms";
import Link from "next/link";
import { notFound } from "next/navigation";
import { getLocale, getTranslations } from "next-intl/server";
import { getViewer, manageUrlFor, nameOnly } from "@/actions/shared";
import { cleanSource, isFullPageLoad, phoneViewCounter, taggedUrl, viewCounters } from "@/lib/source";
import { countAfter } from "@/lib/countLater";
import { headers } from "next/headers";
import { later } from "@/lib/alerts";
import { markMatchNoticesRead } from "@/lib/domain/notices";
import { ActivityFeed } from "@/components/ActivityFeed";
import { AmericanoPanel } from "@/components/AmericanoPanel";
import { AutoRefresh } from "@/components/tournament/AutoRefresh";
import { CreatorPanel } from "@/components/CreatorPanel";
import { EditMatch } from "@/components/EditMatch";
import type { EventFormValues } from "@/components/EventFields";
import { EmailField } from "@/components/EmailField";
import { Footer, Header } from "@/components/Header";
import { SourceTag } from "@/components/SourceTag";
import { JoinBar } from "@/components/JoinBar";
import { joinStateOf } from "@/lib/domain/joinState";
import { JoinInline } from "@/components/JoinInline";
import { KeepTogether } from "@/components/KeepTogether";
import { ReturningPlayer } from "@/components/ReturningPlayer";
import type { BackInDoors } from "@/components/BackInHelp";
import { BackInOpener } from "@/components/BackInOpener";
import { RememberPhone } from "@/components/RememberPhone";
import { WelcomeBack } from "@/components/WelcomeBack";
import { PasskeyAutofill } from "@/components/PasskeyAutofill";
import { pageSignInOptions } from "@/lib/passkeys/page";
import { TelegramReturn } from "@/components/TelegramLogin";
import { hasPasskey, mayRegister } from "@/lib/domain/passkeys";
import { signedInByName } from "@/lib/session";
import { MatchPayments } from "@/components/MatchPayments";
import { CourtBooking } from "@/components/CourtBooking";
import { prepareBooking } from "@/lib/booking/prepare";
import { courtBookedBy, mayMarkBooked } from "@/lib/domain/courtBooked";
import { paymentsFor } from "@/lib/domain/slots";
import { CreateGroupButton } from "@/components/GroupPanel";
import { JoinRequests } from "@/components/JoinRequests";
import { ConfirmLevels } from "@/components/ConfirmLevels";
import { LevelChip } from "@/components/LevelSelect";
import { OpenSpot } from "@/components/OpenSpot";
import { PushToggle } from "@/components/PushToggle";
import { ScorePanel } from "@/components/ScorePanel";
import { ReelProgress } from "@/components/ReelProgress";
import { ReelNames } from "@/components/ReelNames";
import { FilmCard } from "@/components/FilmCard";
import { HighlightsLink } from "@/components/HighlightsLink";
import { MatchNumbers } from "@/components/MatchNumbers";
import { MatchReel } from "@/components/MatchReel";
import { ReelSend } from "@/components/ReelSend";
import { pairName } from "@/lib/domain/reelChoices";
import { REEL_SEND_DAYS, reelState, reelStillAt } from "@/lib/domain/matchReel";
import { driveWhyOf } from "@/lib/domain/googleDrive";
import { matchNumbers } from "@/lib/domain/matchStats";
import { SeriesDoor } from "@/components/SeriesBits";
import { CopyButton, MatchShare } from "@/components/ShareSheet";
import { HeldRowButton } from "@/components/TakeHeld";
import { ListOnBoard } from "@/components/ListOnBoard";
import { SlotActions } from "@/components/SlotActions";
import { StayUpdated } from "@/components/StayUpdated";
import { ThatsMeButton, ThatsMeLine } from "@/components/ThatsMe";
import { LevelAfterJoin } from "@/components/LevelAfterJoin";
import { getDb, type Db } from "@/db";
import { feedKeyFor, feedLinks, stayChannels } from "@/lib/calendarFeed";
import { stayUpdated } from "@/lib/domain/stayUpdated";
import { bindDeepLink } from "@/lib/telegram/deepLinks";
import { calendarTitle } from "@/lib/calendar";
import { isValidShareCode } from "@/lib/codes";
import { baseUrl, emailEnabled, googleDriveKeys, passportKeys, reelUploadUrl } from "@/lib/config";
import { defaultLength, eventEnd, isOver, parseMatchLength } from "@/lib/domain/matchLength";
import { formatEventDay, formatEventDayLong, formatEventTime, formatWeekdayTime, relativeTime, tzLabel, utcToZonedParts, weekdayName } from "@/lib/dates";
import { afterMatchView, SHARE_CARD_AFTER_MATCH } from "@/lib/domain/afterMatch";
import { groupNameSuggestions } from "@/lib/domain/groupNames";
import { canEditMatchDetails, editFormsShown, isClaimable, isOccupied, isSeated, mayMoveStart, organiserAlone } from "@/lib/domain/events";
import { getEventPhotoMeta } from "@/lib/domain/photos";
import { cardImagePath, cardVersion, matchLine } from "@/lib/resultCard";
import { crewTelegramInvite, getGroupById, getGroupMember } from "@/lib/domain/groups";
import { matchCrewGroupLink } from "@/lib/domain/groupAccess";
import { telegramBotId, telegramEnabled } from "@/lib/telegram/api";
import { hasRange, isLevelVerified, joinAsks, joinBarLevel, partnerOffered } from "@/lib/domain/levels";
import { maySendPlayAgainRound, nextGameOf, playAgainActor, playAgainOfferWhen, playAgainRoundOf, rangeWaiverAt, PLAY_AGAIN_AHEAD_DAYS } from "@/lib/domain/playAgain";
import { askLevelAfterJoin } from "@/lib/domain/levelAsk";
import { cleanAgeMin, cleanCategory } from "@/lib/domain/eventTags";
import { playerHasPush } from "@/lib/domain/push";
import { getJoinRequests } from "@/lib/domain/requests";
import { myLevelChecks, verifiersFor } from "@/lib/domain/verify";
import { getClubForBooking, venuesForPicking } from "@/lib/domain/clubs";
import { getEventByCode, getRolodex, rolodexForBrowser, type SlotWithPlayer } from "@/lib/domain/queries";
import { pushEnabled, vapidPublicKey } from "@/lib/pushConfig";
import { confirmedAtOf, lastCorrectionOf, scorePermission } from "@/lib/domain/scores";
import { getTournamentState, pairsOfSeats } from "@/lib/domain/tournament";
import { partnerOf, seatUnits, unitCounts, type SeatUnit } from "@/lib/domain/fixedPairs";
import { isHeldPlace, partnerGoesWith } from "@/lib/domain/slots";
import { keepRecordFor, pastPlayerRows, pastViews, pickable } from "@/lib/domain/heldRecord";
import { firstName, unreachedDue, unreachedHereOf, unreachedLine, unreachedRecords } from "@/lib/domain/unreached";
import { channelsOffered } from "@/lib/coach/reach";
import { BePartnerButton, PairTools, PartnerLink } from "@/components/PairRows";
import { nightField, nightPlan } from "@/lib/domain/tournamentPlan";
import { nextEdition, seriesOfEvent } from "@/lib/domain/series";
import { venueWithCourt } from "@/lib/labels";
import { rangeChip, rangeText, tagChip } from "@/lib/levelText";
import { eventUrl, inviteUrl } from "@/lib/share";
import { countParts, heldSeats, lineupNames, previewText, shareMessage, shareMoment } from "@/lib/domain/groupLine";
import { bindLink, joinLink } from "@/lib/whatsapp/link";
import { mailBlocksAmong, normalAddress } from "@/lib/domain/emailMarks";
import { NO_OFFER, thatsMeOffer, unreachedSignsIn } from "@/lib/domain/thatsMe";
import { anyHintAmong, hintOpen, hintScopeIds } from "@/lib/domain/deviceHintAsk";
import { deviceHintMode } from "@/lib/deviceHint";
import { heldOffers } from "@/lib/domain/heldByName";
import { heldMessageOf, heldRowOffers, type HeldRowOffer } from "@/lib/domain/heldRow";
import { withClientMessages } from "@/i18n/withClientMessages";
import { scorePlayers, seatOfPlayer } from "@/lib/seatProps";
import { fixOpen, fixRights, fixUntil } from "@/lib/domain/fixWindow";
import { playsHeld } from "@/lib/domain/heldPlay";
import { FixOpenPlace, FixPlace } from "@/components/LineupFix";

type Props = { params: Promise<{ code: string }>; searchParams?: Promise<{ s?: string; join?: string; manage?: string; drive?: string }> };

/**
 * One read of the match for each request: `generateMetadata` and the page both want it, and the two
 * read it twice until 16 October 2026. React's `cache` keeps the answer only inside this request's
 * render; a server action reads afresh, and the page it renders after a write is a new render.
 * `readAt` is taken before the read, whichever of the two starts it: the page's `now`, so the notices
 * it marks read are only the ones made before it read the match (`markMatchNoticesRead`).
 */
/** The two pairs of a played match by first names, "Ana & Bo": the reel's team names until a player changes them. */
const reelTeams = (roster: readonly SlotWithPlayer[], one: string, two: string): [string, string] => {
  const side = (team: "a" | "b") => roster.filter((s) => s.team === team && isOccupied(s)).map((s) => firstName(s.player?.displayName ?? s.invitedName ?? ""));
  return [pairName(side("a"), one), pairName(side("b"), two)];
};

const eventOnce = cache(async (db: Db, code: string) => {
  const readAt = new Date();
  return { readAt, detail: await getEventByCode(db, code) };
});

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { code } = await params;
  if (!isValidShareCode(code)) return {};
  const db = await getDb();
  const { detail } = await eventOnce(db, code);
  if (!detail) return {};
  const t = await getTranslations();
  const locale = await getLocale();
  const ev = detail.event;
  const title = calendarTitle(ev, t(ev.type === "match" ? "event.match" : "event.tournament"));
  // The preview under a link pasted in a group: who is in and how many spots are left, so "who's in?"
  // is answered without a tap. The names of the players who are in, as the page shows them; a spot held
  // for somebody is a count, never a name, because they never said yes; never a level (decision E).
  const when = formatWeekdayTime(ev.startsAt, ev.tz, locale);
  const cancelled = ev.status === "cancelled";
  const open = !cancelled && ev.status !== "past" && !isOver(ev, new Date());
  const seats = detail.roster.map((s) => ({ status: s.status, name: s.player?.displayName ?? s.invitedName }));
  const held = open ? heldSeats(seats) : 0;
  const description = cancelled
    ? [t("og.cancelled"), when, ev.venueName].filter(Boolean).join(" · ")
    : previewText({
        when,
        venue: ev.venueName,
        names: lineupNames(seats),
        capacity: ev.capacity,
        held: held ? t("shareText.held", { count: held }) : null,
        spots: open ? t("shareText.spots", { count: detail.roster.filter(isClaimable).length }) : null,
      });
  return {
    title,
    description,
    openGraph: { title, description, url: eventUrl(baseUrl(), code), type: "website" },
    twitter: { card: "summary_large_image", title, description },
    alternates: { types: { "application/json+oembed": `${baseUrl()}/api/oembed?url=${encodeURIComponent(eventUrl(baseUrl(), code))}&format=json` } },
  };
}

async function EventPage({ params, searchParams }: Props) {
  const query = await searchParams;
  const source = cleanSource(query?.s);
  // "I'm in" in a message outside Telegram (`playAgainJoinUrl`): the join step opens by itself; nothing is joined.
  const openJoin = query?.join === "1";
  // An organizer link that did not work (`/[code]/manage/[manage]`): the page says so instead of only lacking the tools.
  const wrongManage = query?.manage === "wrong";
  // "Choose from Google Drive" that came back without the film (`/api/google/drive/callback`): the reel card says why.
  const driveWhy = driveWhyOf(query?.drive);
  const { code } = await params;
  if (!isValidShareCode(code)) notFound();
  // Taken before the first read, by whichever of the page and its metadata read the match first
  // (`eventOnce`): the notices this page marks read are the ones made before it read the match
  // (`markMatchNoticesRead`), never one a join made while the page was still reading.
  const db = await getDb();
  const { readAt: now, detail } = await eventOnce(db, code);
  if (!detail) notFound();
  const [t, locale, viewer] = await Promise.all([getTranslations(), getLocale(), getViewer(db, detail)]);

  const { event: ev, roster, waitlist, creator } = detail;
  const base = baseUrl();
  const url = eventUrl(base, code);
  const occupied = roster.filter(isOccupied).length;
  const spotsLeft = roster.filter(isClaimable).length;
  const started = now.getTime() >= ev.startsAt.getTime();
  // Over when its own length has run out (60, 90 or 120 minutes, the organiser's pick), or the sweep said so.
  const over = ev.status === "past" || isOver(ev, now);
  const cancelled = ev.status === "cancelled";
  const live = !cancelled && started && !over;
  const me = viewer.player;
  // The organiser sees whose email stopped arriving, beside the name, so they can send the link
  // another way, and which held place's address asked for no mail from organisers (no "Invite emailed"
  // for it). One read for the whole roster; nobody else sees it (src/lib/domain/emailMarks.ts).
  const blocks = viewer.isCreator && emailEnabled() ? await mailBlocksAmong(db, [...roster, ...waitlist].flatMap((s) => [s.player?.email, s.invitedEmail])) : { marked: new Set<string>(), optedOut: new Set<string>() };
  const didBounce = (a: string | null | undefined) => Boolean(a) && blocks.marked.has(normalAddress(a));
  const optedOut = (a: string | null | undefined) => Boolean(a) && blocks.optedOut.has(normalAddress(a));
  // The address a held place's invitation went to: none for an address that opted out, which got nothing.
  const emailedTo = (s: SlotWithPlayer) => (s.status === "invited" && s.invitedEmail && emailEnabled() && !optedOut(s.invitedEmail) ? s.invitedEmail : null);
  const mySlot = me ? [...roster, ...waitlist].find((s) => s.playerId === me.id) : undefined;
  // A place the organiser holds for this very record (a past player picked for it, the owner's decision
  // of 11 October 2026) is not a seat: the viewer is not in until they take it, and Join takes it
  // (`joinEvent`), on a full match too. It used to read as "in", with Leave.
  const myHeld = Boolean(mySlot && isHeldPlace(mySlot, ev.capacity));
  const isMember = Boolean(mySlot && isOccupied(mySlot) && mySlot.position <= ev.capacity);
  const isWaitlisted = Boolean(mySlot && isOccupied(mySlot) && mySlot.position > ev.capacity);
  const waitlistPosition = isWaitlisted ? waitlist.findIndex((s) => s.id === mySlot!.id) + 1 : 0;
  // The step between a shared link and a seat: a view by somebody with no seat here, under the link's
  // tag (docs/OPERATING.md, "From a shared link to a seat"). One counter upsert after the response, on
  // a full page load only: never the 20-second refresh of a live night, a server action or a prefetch.
  // While the organiser holds the only seat, `view_lone` too: one more upsert, on such views only.
  // Beside it, a phone's full load of a match still to come, by whether the browser knows the viewer
  // (`view_known_<class>`, `view_anon_<class>`). Every key of this request, the layout's `pageviews`
  // included, goes in one statement after the answer (`countAfter`).
  const h = await headers();
  const ua = h.get("user-agent") ?? "";
  const fullLoad = isFullPageLoad(h);
  const phoneView = phoneViewCounter({ ua, fullLoad, upcoming: !cancelled && !started, known: Boolean(me) });
  const viewKeys = [...viewCounters({ source, seated: Boolean(mySlot) || viewer.isCreator, ua, fullLoad, lone: organiserAlone(roster, ev.creatorPlayerId) }), ...(phoneView ? [phoneView] : [])];
  await countAfter(db, viewKeys);
  // Opening the match reads its notices, so the bell counts only what this person has not seen (the
  // owner's question, 12 October 2026). One indexed update after the response, for a signed-in viewer,
  // a tap from My matches included; the header of this response may still show the old count. Only the
  // notices made by `now`, before the page read the match: a join recorded while the page was reading
  // and streaming is not on this screen, so it stays new.
  if (me) await later(() => markMatchNoticesRead(db, me.id, ev.id, now));

  // Level range: players outside it ask to join; the organizer decides.
  const levelRange = { min: ev.levelMin, max: ev.levelMax };
  const ranged = hasRange(levelRange);
  const requests = ranged ? await getJoinRequests(db, ev.id) : [];
  const myRequest = me ? requests.find((r) => r.playerId === me.id) : undefined;
  // Only while the match is neither called off nor over: an approval there is refused, and a decline told the player about a dead match.
  const pendingRequests = viewer.isCreator && !cancelled && !over ? requests.filter((r) => r.status === "pending") : [];
  // Sequential, like everything else on this page: the pooler stalls on pipelined bursts (rule 8).
  const paid = ev.cost ? await paymentsFor(db, ev.id) : [];
  // Seat ids only: a player id never goes to a browser (src/lib/seatProps.ts). The viewer's own row is named by its seat.
  const payments = paid.map((r) => ({ slotId: r.slotId, name: r.name, claimed: Boolean(r.claimedAt), paid: Boolean(r.paidAt) }));
  const mySeatPaid = me ? (paid.find((r) => r.playerId === me.id)?.slotId ?? null) : null;
  // Confirmed levels only: who can confirm the viewer's, and whom they already asked.
  const verifiers = ranged && ev.levelVerifiedOnly && !cancelled && !over ? await verifiersFor(db, ev) : [];
  const myChecks = me && verifiers.length > 0 ? await myLevelChecks(db, me.id) : [];
  const verifierDTOs = verifiers.map((v) => (v.kind === "coach" ? { key: `coach:${v.id}`, name: v.name, target: { coachId: v.id } } : { key: `club:${v.slug}`, name: v.name, target: { clubSlug: v.slug } }));
  const askedKeys = myChecks.map((c) => (c.coachId ? `coach:${c.coachId}` : `club:${c.clubSlug}`));

  const joinState = joinStateOf({
    cancelled,
    over,
    started,
    member: isMember,
    waitlisted: isWaitlisted,
    held: myHeld,
    request: myRequest?.status === "pending" || myRequest?.status === "declined" ? myRequest.status : null,
    spotsLeft,
    whenFull: ev.whenFull,
  });
  // Somebody the organiser already played a finished, scored match with is not held to the range
  // (DECIDING rules 21 and 37): the button says Join, not "Ask to join", or on a confirmed-levels-only
  // match the bar asks for a confirmed level, as the server does. One read, only for a viewer the range would hold.
  // A place held for this very record asks no range at all (`joinBarLevel`'s `held`), so no read for it.
  const rangeWaived = me && ranged && !viewer.isCreator && !myHeld && (joinState === "join" || joinState === "join_waitlist" || joinState === "requested") ? await rangeWaiverAt(db, ev, me, now) : null;
  // The bar's reading of the viewer's level, for the open spot's words too: "Ask to join" where the tap only asks.
  const barLevel = joinBarLevel({ range: ranged ? levelRange : null, level: me?.level ?? null, verifiedOnly: ev.levelVerifiedOnly, verified: me ? isLevelVerified(me) : false, waived: rangeWaived, held: myHeld });

  const typeLabel = t(ev.type === "match" ? "event.match" : "event.tournament");
  const title = calendarTitle(ev, typeLabel);
  const day = formatEventDay(ev.startsAt, ev.tz, locale);
  const time = formatEventTime(ev.startsAt, ev.tz, locale);
  const courtNumber = (n: string) => t("event.courtNumber", { n });
  const venue = venueWithCourt(ev, { venueTbd: t("event.venueTbd"), courtNumber });
  // Null unless a WhatsApp number is configured, so the block simply is not there (rule 4).
  const waJoin = joinLink(code);
  // "Court booked ✓ (by Ana)": a player booked and paid in the club's own app and said so (DECIDING rule 36).
  const booked = courtBookedBy(detail);
  const bookedText = booked ? (booked.name ? t("event.courtBookedBy", { name: booked.name }) : t("event.courtBooked")) : null;
  const shareVenue = bookedText ? `${venue} · ${bookedText}` : venue;
  const lineSeats = roster.map((s) => ({ status: s.status, name: s.player?.displayName ?? s.invitedName }));

  const participants = roster.filter(isOccupied);
  const isTournament = ev.type === "tournament";
  // Tournaments: reserved-but-unaccepted names count towards round 1 (placeholders get a player id when it is generated).
  const namedSlots = isTournament ? roster.filter((s) => isOccupied(s) || s.status === "invited") : participants;
  const participantIds = namedSlots.map((s) => s.playerId).filter((x): x is string => Boolean(x));
  // A confirmed score stays open to the players for a day after the organiser's save (the owner, 13 November
  // 2026: "Players can correct"); the activity the page already read says when that save was.
  const perm = scorePermission({ event: ev, now, viewerPlayerId: me?.id ?? null, isCreator: viewer.isCreator, participantIds, confirmedAt: confirmedAtOf(detail.activity) });
  const lastFix = ev.scoreLockedByCreator ? lastCorrectionOf(detail.activity) : null;
  const correction = lastFix
    ? { by: participants.find((s) => s.playerId === lastFix.by)?.player?.displayName ?? t("activity.someone"), from: lastFix.from, to: lastFix.to, canPutBack: viewer.isCreator }
    : null;
  const correctUntil = perm.allowed && perm.correctUntil ? `${formatEventDay(perm.correctUntil, ev.tz, locale)} ${formatEventTime(perm.correctUntil, ev.tz, locale)}` : null;
  const enteredBy = detail.scores[0]?.enteredByPlayerId ? (participants.find((s) => s.playerId === detail.scores[0].enteredByPlayerId)?.player?.displayName ?? null) : null;
  const showScore = started && !cancelled && ev.type === "match";
  // After the score, the card itself: the court photo and WhatsApp one tap away. The owner, 24
  // September: right after the match is when players forward it, and a WhatsApp group only ever gets
  // it by hand, so the hand has to find it here. One light read, only once a score exists.
  const result = showScore && detail.scores.length > 0 ? matchLine(t as unknown as (key: string, values?: Record<string, string | number>) => string, detail) : null;
  const resultPhoto = result ? await getEventPhotoMeta(db, ev.id).catch(() => null) : null;
  // The numbers of a filmed match (`match_stats`): one read on the match's own index, and only once it has started.
  const numbers = showScore ? await matchNumbers(db, ev.id).catch(() => []) : [];
  // The card's page, not the match page: its og:image is the result card (`/[code]/card`'s `generateMetadata`),
  // so a shared link shows the card as its preview. The match page's og:image is the invitation.
  const resultCardUrl = taggedUrl(`${baseUrl()}/${code}/card`, "card");
  // Without a court photo the card's background is the reel's team announcement, when the match has a reel.
  const reelStill = result && !resultPhoto ? await reelStillAt(db, ev.id, now).catch(() => null) : null;
  const resultCard = result
    ? {
        href: `/${code}/card`,
        image: cardImagePath(code, cardVersion(detail, resultPhoto, reelStill)),
        alt: result.line,
        shareUrl: resultCardUrl,
        shareText: t("shareText.result", { line: result.line, day, url: resultCardUrl }),
        photo: me && (viewer.isCreator || isSeated(detail, me.id)) ? { has: Boolean(resultPhoto), canRemove: Boolean(resultPhoto && (resultPhoto.uploadedByPlayerId === me.id || viewer.isCreator)), reel: Boolean(reelStill) } : null,
      }
    : null;
  // Fixed pairs (decision F): the list reads as pairs and singles, and the draw and the table as pairs.
  const fixedPairs = isTournament && ev.fixedPairs;
  const rosterUnits = fixedPairs ? seatUnits(roster) : [];
  const pairCount = unitCounts(rosterUnits).pairs;
  const myPartner = fixedPairs && mySlot ? partnerOf([...roster, ...waitlist], mySlot) : null;
  const tstate = isTournament ? await getTournamentState(db, ev, participantIds, fixedPairs ? pairsOfSeats(namedSlots) : []) : null;
  // Leaving takes the partner along only when they are still the name this player gave (one read, only then).
  const partnerGoes = myPartner?.status === "invited" && mySlot ? await partnerGoesWith(db, ev, mySlot) : false;
  const levelOf = new Map<string, number | null>(namedSlots.filter((s) => s.playerId).map((s) => [s.playerId!, s.player?.level ?? null]));
  // A row of standings is keyed by its player's seat, never by the player id (src/lib/seatProps.ts).
  const seatOf = seatOfPlayer(namedSlots);
  const nameOf = new Map<string, string>(namedSlots.filter((s) => s.playerId).map((s) => [s.playerId!, `${s.player?.displayName ?? s.invitedName ?? "?"}${me && s.playerId === me.id ? ` (${t("common.you")})` : ""}`]));
  const canPlayAgain = viewer.isCreator || isMember;
  // The reel of a filmed match (`match_reels`): one read on the
  // match's unique index, only once it has started. A failed read shows no reel, never an error page.
  // A reel that plays is for anybody with the match's link (the owner, 6 December 2026: "Anyone can see the reel if
  // they have the match page link"); it already was on the reel's own page. Its bar, its questions and the cards that
  // send a film stay with the match's own people.
  const reelAny = started && !cancelled && ev.type === "match" ? await reelState(db, ev.id, now).catch(() => null) : null;
  const reel = canPlayAgain || reelAny?.kind === "ready" ? reelAny : null;
  // The reel's job starts by itself for two pairs of two (`fastReelStart`), from clips or the whole film; for any other
  // line-up, or a link to a drive, a person makes it.
  const autoReel = (["a", "b"] as const).every((team) => roster.filter((s) => s.team === team && s.playerId && isOccupied(s)).length === 2);
  // "Play again": this match's day and time a week on by default, now and 90 days on as the bounds, all as
  // the wall clock where it is played; and whether its one round already went out (one read, only for
  // somebody who is offered the button on a scored match or a locked americano), and whether this viewer's tap sends it.
  const wall = (at: Date) => {
    const p = utcToZonedParts(at, ev.tz);
    return `${p.date}T${p.time}`;
  };
  const playAgainOffered = canPlayAgain && !cancelled && (detail.scores.length > 0 || (isTournament && ev.scoreLockedByCreator));
  const round = playAgainOffered ? await playAgainRoundOf(db, ev.id) : null;
  const playAgainSent = Boolean(round);
  // The game this match's players play next, when it exists already: the one its round announced, else
  // the organiser's own at this club in the next 14 days (one read down `events_venue_slug_idx`). The
  // control then defaults to its day and time, so one tap lands on it and the week is not split in two.
  const upcoming = playAgainOffered ? await nextGameOf(db, ev, round?.nextCode ?? null, now) : null;
  const nextGame = playAgainOfferWhen(ev, upcoming, now);
  // The organiser, or a seat taken by the start, on a played match: one more read, only while the round is unsent.
  // The organiser on the manage link with no player here taps as the organiser (`playAgainActor`).
  const tapper = playAgainOffered && !playAgainSent ? playAgainActor({ playerId: me?.id, isCreator: viewer.isCreator }, ev) : null;
  const playAgainSends = tapper ? await maySendPlayAgainRound(db, ev.id, tapper, now) : false;
  const playAgain = playAgainOffered
    ? {
        defaultWhen: `${nextGame.date}T${nextGame.time}`,
        minWhen: wall(now),
        maxWhen: wall(new Date(now.getTime() + PLAY_AGAIN_AHEAD_DAYS * 24 * 3600_000)),
        sent: playAgainSent,
        sends: playAgainSends,
        next: upcoming ? { code: upcoming.code, when: `${formatEventDay(upcoming.startsAt, upcoming.tz, locale)} ${formatEventTime(upcoming.startsAt, upcoming.tz, locale)}` } : null,
      }
    : null;
  // After the result is in, the organizer can confirm the levels of the people they played with.
  const levelCandidates = participants
    .filter((s) => s.player && s.playerId !== ev.creatorPlayerId && s.player.level != null)
    .map((s) => ({ id: s.id, name: s.player!.displayName, level: s.player!.level!, verified: isLevelVerified(s.player!) }));
  const creatorBanner = viewer.isCreator && started && !cancelled && ((ev.type === "match" && detail.scores.length === 0) || (isTournament && (tstate?.scoredMatches ?? 0) === 0 && (tstate?.rounds.length ?? 0) > 0));
  // A tournament has no "final score": the banner names the first round still waiting for one.
  const waitingRound = tstate?.rounds.find((r) => r.matches.some((m) => m.sideA == null || m.sideB == null))?.roundNumber ?? null;
  // The night at a glance under the title (src/lib/domain/tournamentPlan.ts), computed once and handed
  // to the panel too, so the chips and the panel's sample before round 1 name the same courts.
  // The count: the names round 1 would draw, or the field the organiser opened while it cannot start.
  // Fixed pairs: the names round 1 would draw are the players of complete pairs.
  const night = tstate ? nightPlan({ players: nightField({ format: tstate.format, names: fixedPairs ? 2 * pairCount : namedSlots.length, capacity: ev.capacity, roundsDrawn: tstate.rounds.length, fixedPairs }), courts: ev.courts, format: tstate.format, pointsPerMatch: ev.pointsPerMatch, gamesTo: ev.gamesTo, durationMinutes: ev.durationMinutes, fixedPairs }) : null;
  // The format's name, as the create form says it (FORMAT_KEYS lives in a client module, which a server page cannot read values from).
  // "Who is here?" before round 1, for whoever may start it (the organiser or a manage link): the
  // names round 1 would draw, then the waiting list, which plays only when ticked (src/lib/domain/checkIn.ts).
  const checkIn =
    tstate && tstate.rounds.length === 0 && viewer.isCreator && !ev.scoreLockedByCreator && !cancelled && !over
      ? {
          listed: namedSlots.map((s) => ({ id: s.id, name: s.player?.displayName ?? s.invitedName ?? "?", pairId: s.pairId })),
          // A fixed-pairs night's waiting pair may hold a reserved partner: a named spot like any other.
          waiting: waitlist.filter((s) => (fixedPairs ? s.status !== "empty" && s.status !== "declined" : s.status === "joined" && s.playerId)).map((s) => ({ id: s.id, name: s.player?.displayName ?? s.invitedName ?? "?", pairId: s.pairId })),
        }
      : null;
  // The night is running: round 1 drawn, scores not final. Every open page asks again every twenty
  // seconds, as the competition's screen does (`AutoRefresh`), so one phone's score reaches the rest.
  const liveNight = Boolean(tstate && tstate.rounds.length > 0) && !ev.scoreLockedByCreator && !cancelled && !over;
  const formatName = tstate ? t(({ americano: "create.formatAmericano", mexicano: "create.formatMexicano", king: "create.formatKing" } as const)[tstate.format]) : null;

  const group = ev.groupId ? await getGroupById(db, ev.groupId) : null;
  // "Join the crew's Telegram group" (DECIDING rule 31): for a crew member who holds a seat here, the
  // invite the crew page hands its members. Two reads by key (the member row, then `crewTelegramInvite`),
  // only for a seated player of a crew match on a deployment with a bot (rules 4, 8 and 12).
  const crewMember = group && me && isMember && telegramEnabled() ? await getGroupMember(db, group.id, me.id) : null;
  const crewChat = crewMember ? matchCrewGroupLink(crewMember, isMember, await crewTelegramInvite(db, crewMember.groupId)) : null;
  // An Open that repeats: every edition names its series; a finished tournament offers its organizer the door once.
  const seriesRow = ev.seriesId ? await seriesOfEvent(db, ev) : null;
  const seriesNext = seriesRow ? await nextEdition(db, seriesRow.id, now) : null;
  const canMakeSeries = Boolean(me) && me?.id === ev.creatorPlayerId && isTournament && Boolean(ev.standings) && !ev.seriesId && !cancelled;
  const levelChip = rangeChip(t, levelRange);
  // Who it is for, beside the level: information, never a gate (eventTags.ts).
  const forChip = tagChip(t, ev);
  const levelRangeText = ranged ? rangeText(t, levelRange) : "";
  const statusChip = cancelled
    ? { cls: "chip-danger", label: t("event.statusCancelled") }
    : over
      ? { cls: "chip-muted", label: t("event.statusPast") }
      : live
        ? { cls: "chip-live", label: t("event.statusLive") }
        : spotsLeft === 0
          ? { cls: "chip-full", label: t("event.statusFull") }
          : { cls: "chip-open", label: t("event.statusOpen") };

  // Sequential, not parallel: the pooler stalls on pipelined bursts (rule 8).
  // The organiser and every seated player may change the details (canEditMatchDetails), so both get the form.
  const canEdit = canEditMatchDetails(detail, { isCreator: viewer.isCreator, playerId: me?.id });
  // The venue picker's three reads, only where an edit form shows (`editFormsShown`): the organiser's
  // panel until the match is called off, and a seated player's "Change details" below.
  const forms = editFormsShown({ isCreator: viewer.isCreator, canEdit, cancelled, over });
  const venues = forms.organiser || forms.player ? await venuesForPicking(db, ev.creatorPlayerId, { tz: ev.tz }) : [];
  // Once it has started, only the organiser moves the start (`mayMoveStart`, the rule `updateEvent` holds).
  const startLocked = canEdit && !mayMoveStart(ev, { playerId: me?.id, asOrganiser: viewer.isCreator }, now);
  // The court: "Book this court" opens the club's own booking, prepared as far as its platform's public
  // pages allow (src/lib/booking/prepare.ts), for the organiser and the players; the match's own
  // booking link, when the organiser gave one, stays where it was. One read, only for them.
  const canMarkBooked = !cancelled && !over && mayMarkBooked(detail, me?.id);
  // The booking link is a platform's invitation for strangers when `madeToShare` takes it: "Join this booking on …", never "Book on …".
  const invite = madeToShare(ev.bookingUrl);
  // With the head of its cache for a match inside the three days a read covers: Playtomic's checkout,
  // filled in, when Playtomic listed exactly this start and length (the owner, 11 October 2026; `checkoutFor`).
  // Not once the match has started: nobody books a court that is already being played on, so "Book this
  // court" goes and the club is not read. "I booked it", the booked line and "Undo" stay until the end.
  const venueClub = canMarkBooked && !started && !ev.bookingUrl && ev.venueSlug ? await getClubForBooking(db, ev.venueSlug, { cache: ev.startsAt.getTime() < now.getTime() + 4 * 24 * 3600_000 }) : null;
  // Only a club somebody vetted (`mayPrepareFor`): never the website a player typed when listing a club.
  const prepared = venueClub ? prepareBooking(venueClub, { start: ev.startsAt, minutes: ev.durationMinutes, tz: ev.tz, court: ev.court }, { cache: venueClub.cache, now }) : null;
  // The slot beside the link in the club's own zone, the one its day link uses, so the two never name different days.
  // A checkout names the court it holds, which is the match's own court when the platform listed it.
  const clubTz = venueClub?.tz || ev.tz;
  const slotCourt = prepared?.prepared === "checkout" ? (prepared.court ?? null) : ev.court;
  const slotLine = [formatEventDay(ev.startsAt, clubTz, locale), formatEventTime(ev.startsAt, clubTz, locale), t("event.minutes", { minutes: ev.durationMinutes }), slotCourt ? (/^\d{1,3}$/.test(slotCourt) ? courtNumber(slotCourt) : slotCourt) : null].filter(Boolean).join(", ");
  // The organiser's suggestions, only while a spot can still be reserved (the open spot takes them in no
  // other state, and a past match's payload carried them all the same). A session by name that proved
  // nothing gets the names alone, never an email or a phone: since the owner's decision of 11 October
  // 2026 "That's me" signs in a record that organised only past matches, and these are other people's.
  const reserving = viewer.isCreator && !cancelled && !over;
  const rolodexAll = reserving ? await getRolodex(db, ev.creatorPlayerId) : [];
  const namesAlone = reserving && (await nameOnly(me));
  // The manage link is a lasting credential: none for a session by name that proved nothing (`manageUrlFor`).
  const organiserManageUrl = viewer.isCreator ? await manageUrlFor(me, ev) : null;
  // Suggestions never include people already in this match (joined, confirmed or invited).
  const inEventIds = new Set([...roster, ...waitlist].filter((s) => s.playerId && s.status !== "empty" && s.status !== "declined").map((s) => s.playerId!));
  // The same list twice over: the organiser's suggestions leave these people out, and a stranger
  // typing one of these names is offered the way back in rather than a second row of their own.
  const namesHere = [...roster, ...waitlist].filter((s) => s.status !== "empty" && s.status !== "declined").map((s) => s.player?.displayName ?? s.invitedName ?? "").filter(Boolean);
  const inEventNames = new Set(namesHere.map((n) => n.trim().toLowerCase()));
  // "Played with you" (the owner, 11 October 2026: "Yes, keep the record"): the records that sat in a
  // taken seat beside the organiser, or in the organiser's matches, names only. A pick keeps the record
  // on the held place, found again on the server from the name. Three bounded reads, for the organiser
  // only and only while a spot can still be reserved (`pastPlayerRows`). None for a session by name that
  // proved nothing (since 6 November 2026): its holds keep no record at any door (`nameOnly`), so it gets
  // no chips, no "Is this Danny…?" and no "Keep Danny's matches", and three reads fewer.
  const pastPlayers = reserving && !namesAlone ? await pastPlayerRows(db, ev.creatorPlayerId, now) : [];
  // Every record with a row here, a declined place included: one record holds one place per match.
  const idsHere = new Set([...roster, ...waitlist].flatMap((s) => (s.playerId ? [s.playerId] : [])));
  const playedWithYou = pickable(pastPlayers, { ids: idsHere, names: namesHere });
  // "Is this Danny, who played with you on Sep 13 at Kross Padel?" before a typed or pasted name is held
  // (the owner, 12 October 2026): names, days and clubs only, the records here left out. One array for
  // every open spot and the paste box, so the page carries it once.
  const pastAsk = pastViews(pastPlayers, idsHere);
  // The line-up of a played match put right (the owner's decision of 24 November 2026, src/lib/domain/fixWindow.ts):
  // to seven days after the end, the organiser and the players change who played, and anybody signed in
  // without a seat takes an open place or a player's place. No read. While the match is on, the rows keep
  // their own controls (the organiser's held places and their links, Join), so the window's controls show
  // once it is over; the server takes them from the start, and the score's pairs name held places from the
  // start too. The "Played with you" names under "Who played?" are the editor's own past players, as the
  // server finds them again (`fixPutAction`): three bounded reads, only for an editor in the window, and
  // none for a session by name that proved nothing, whose picks the server drops.
  const fixWindowOpen = fixOpen(ev, now);
  const fix = fixRights(ev, now, { signedIn: Boolean(me), organiser: viewer.isCreator, seated: isMember });
  const fixing = over && (fix.edit || fix.take || fix.replace);
  const fixPast = fixing && fix.edit && me && !(await nameOnly(me)) ? await pastPlayerRows(db, me.id, now) : [];
  const fixPlayed = pickable(fixPast, { ids: idsHere, names: namesHere });
  const fixEnds = fixUntil(ev);
  const playedKeys = new Set(playedWithYou.map((n) => n.trim().toLowerCase()));
  // The same person twice would be two chips of one name: a past player's chip stands for them.
  const rolodex = rolodexAll.filter((r) => !(r.playerId && inEventIds.has(r.playerId)) && !inEventNames.has(r.name.trim().toLowerCase()) && !playedKeys.has(r.name.trim().toLowerCase()));
  // A held row whose record is one of those past players: it keeps their matches (the line under it).
  const pastIds = new Set(pastPlayers.map((p) => p.id));
  // "Kicksmash can't reach Tim and Adrian. Send them the link." (the owner's decision of 15 October 2026,
  // DECIDING rule 7): the free-seat offer's own past partners of this match (a match that ended in the
  // last 60 days, `partnersQuery`) that it would want and cannot reach, first names only. For the
  // organiser's own view of a match with a seat open, before it starts; from the rows and the activity
  // this page read (who left or was taken out) and one bounded read (`unreachedRecords`; the ids stay here, the line gets first names). Nobody else ever gets it.
  // Whom the line leaves out is `unreachedHereOf`, the same answer "That's me" for an unreached partner asks (D6).
  const unreachedRecs = reserving && unreachedDue(ev, spotsLeft, now, viewer.isCreator) ? await unreachedRecords(db, ev, unreachedHereOf(detail), channelsOffered(), now) : [];
  const unreachedNames = unreachedRecs.map((r) => firstName(r.name));
  const unreachedParts = unreachedLine(unreachedNames);
  // "They sign in as themselves" only where it is true of every name on the line (D6, `unreachedSignsIn`):
  // a partner "That's me" refuses keeps the plain "Send them the link.".
  const unreachedSignIn = unreachedRecs.length > 0 && (await unreachedSignsIn(db, ev, unreachedRecs, now));
  // Words only since 9 November 2026: the one share in the bar sends the match link, so the line has no button of its own.
  const unreached = unreachedNames.length > 0 ? t(unreachedSignIn ? "creator.unreachedSignIn" : "creator.unreached", { names: new Intl.ListFormat(locale, { type: "conjunction" }).format([...unreachedParts.shown, ...(unreachedParts.more ? [t("creator.unreachedMore", { count: unreachedParts.more })] : [])]) }) : null;
  // "That's me" (DECIDING rule 34): a browser that knows nobody signs in as a record of this match or
  // its crew by name, inside the owner's limits; a browser that already made its own new record folds
  // it into the old one. One bounded read, and none for a viewer the rule can never apply to (the
  // organiser, a manage link included, has their own way in).
  // What this deployment runs, for the doors a held record proves itself with (the email code, Telegram).
  const runs = { email: emailEnabled(), telegram: Boolean(telegramBotId()) };
  const offer = cancelled || viewer.isCreator ? NO_OFFER : await thatsMeOffer(db, { id: ev.id, groupId: ev.groupId, creatorPlayerId: ev.creatorPlayerId }, me, namesHere, now, runs);
  const offerOnRoster = (id: string | null) => Boolean(id) && (offer.ids.has(id!) || offer.fold?.id === id);
  // After the end, the line-up, "Play again", "Edit score", Organizer tools and "Confirm levels" are for the
  // organiser and the players (the owner, 26 November 2026; `afterMatchView`). A visitor gets the result, the
  // card and its share, and no line that asks them to sign in. "Play again" (`canPlayAgain`), Organizer tools
  // and "Confirm levels" (`viewer.isCreator`) and "Edit score" (`perm`) already held to that; the line-up did not.
  // Two doors keep the line-up for somebody outside it, each behind its constant: the line-up fix for a signed-in
  // viewer, and "That's me" for a browser that knows nobody.
  const after = afterMatchView({ over, organiser: viewer.isCreator, member: isMember, signedIn: Boolean(me), fixDoor: fix.take || fix.replace, thatsMeDoor: !me && offer.ids.size > 0 });
  // Every place with the name its row shows, once: the held rules read these (`heldVerdict`, `heldRowOffers`).
  const seatsWithNames = [...roster, ...waitlist].map((s) => ({ ...s, playerName: s.player?.displayName ?? null }));
  // The held place by name (DECIDING rule 34, the owner, 11 October 2026): "Take Danny's held place"
  // under a typed name, wherever `heldVerdict` says yes. Over the rows this page read already, so it costs
  // no read; never for the organiser, a manage link included. Since 6 November 2026 the row itself shows
  // "I'm Danny" too (`heldRows`, the owner's decision C), and the typed name stays as the second way.
  const held = viewer.isCreator ? [] : heldOffers(ev, seatsWithNames, me ? { id: me.id, name: me.displayName } : null, now);
  const heldNames = held.map((h) => h.name);
  // A browser that knows a record of a held place's name, with no place here: the rule offers it that
  // place alone (`heldVerdict`: its own name, one place of it), and Join offers the place, never a second Danny.
  const heldForMe = me && held.length > 0 ? held[0].name : null;
  // "I'm Danny" on each held row this browser may take, one tap (the owner's decision C of 6 November 2026):
  // the kind only, from the rows and `thatsMeOffer` read already (`heldRowOffers`), so it costs no read.
  // Never for the organiser or a manage link, and none on a match called off or over.
  const heldRows: Map<string, HeldRowOffer> =
    viewer.isCreator || cancelled || over
      ? new Map()
      : new Map(heldRowOffers(ev, seatsWithNames, me ? { id: me.id, name: me.displayName } : null, { claimable: offer.ids, doors: offer.doors, fold: offer.fold?.id ?? null }, now).map((o) => [o.slotId, o]));
  // The organiser's one message under the line-up (the owner's decision A of 6 November 2026): the held
  // places a browser that knows nobody can take from the plain link, and the others. One bounded read,
  // only while a held place keeps a record with no typed address and no twin (`heldMessageOf`). All the
  // places go in, the waiting list too, so a waiting namesake closes a place here as it does at the tap.
  const heldMsg = reserving && !fixedPairs ? await heldMessageOf(db, ev, seatsWithNames, now, runs) : null;
  // "Remind me 1 hour before", for a seated player of a match still to come. Never for a session by name
  // that proved nothing: every notification carries the personal link, a full sign-in (DECIDING rule 34;
  // `subscribePushAction` refuses it too). Two cookie reads, then one lookup, only for a viewer it shows to.
  const pushHere = Boolean(me && isMember && !cancelled && !started && pushEnabled()) && !(await nameOnly(me));
  const hasPush = pushHere && me ? await playerHasPush(db, me.id) : false;
  // "Played before?", open under the name field of a join form, for a browser that knows nobody (the
  // owner, 12 October 2026, with passkeys, DECIDING rule 39): Face ID or a fingerprint, the email code,
  // Telegram, each where this deployment runs it. No read: what the deployment runs, and nothing else.
  const botId = me ? null : telegramBotId();
  const backIn: BackInDoors | null = me ? null : { email: emailEnabled(), telegram: botId ? { botId, lang: locale, authUrl: `${base}/api/telegram/login` } : null };
  // "Welcome back, Tim?" (the device hint's question, DECIDING rule 40): for a browser that knows nobody, on
  // a match not called off and not started, with `DEVICE_HINTS` at ask. One bounded `exists` over the
  // records this page shows such a browser (a seat, a waiting place, a held place that keeps a record:
  // `hintScopeIds`, from the places read already), down `device_hints_player_idx`. Only where it says yes
  // does the client part send the browser's values, once per match in a tab; an anonymous view of a match
  // where nobody is remembered reads this one row at most and sends nothing.
  const hintAsk = !me && !viewer.isCreator && hintOpen(ev, now) && deviceHintMode() === "ask" ? await anyHintAmong(db, hintScopeIds([...roster, ...waitlist]), now) : false;
  // A join form this viewer can open here: an open spot, or the waiting list's form. With none (a full
  // match with no waiting list, a past or called-off one, a fixed-pairs night's bar), the closed line
  // under the line-up stays, so the way back in is never gone from the page.
  const joinFormHere = !me && ((joinState === "join" && !fixedPairs) || joinState === "join_waitlist");
  // The passkey above the keyboard in the player's own name field (the owner, 28 October 2026): the page's
  // own challenge, for a browser that knows nobody on a match it can still join. No read and no call:
  // 32 random bytes and an HMAC (src/lib/passkeys/page.ts); null while the kill switch is off.
  const autofill = !me && !cancelled && !over ? pageSignInOptions(now) : null;
  // "Remember me on this phone" (DECIDING rule 39): for a seated player whose session may save a passkey
  // (never one by name) and whose record has none. A cookie read, then one lookup down
  // `passkeys_player_idx`, only for such a viewer; an anonymous view reads nothing for it.
  // The card stays on the page for such a session once the passkey is saved (`offer` false), so its
  // "This phone remembers you now." survives the render a cookie change in the action brings.
  const offerable = me && (isMember || isWaitlisted) && !cancelled && !over ? me : null;
  const rememberSession = offerable ? mayRegister({ playerId: offerable.id, byName: await signedInByName(offerable.id) }, offerable) : false;
  const rememberOffer = rememberSession && offerable ? !(await hasPasskey(db, offerable.id)) : false;
  // The moment somebody is in: where they hear about this match, asked once (src/lib/domain/stayUpdated.ts).
  // A player who asked to join and waits for the answer too (the owner's decision of 16 October 2026, D5:
  // "Show the card to them"): the answer reaches them on the channel they give here.
  const requested = joinState === "requested";
  const stay = me && (isMember || isWaitlisted || requested) && !cancelled && !over ? stayUpdated(me, stayChannels()) : null;
  // A session by name that proved nothing gets no invitation, because it carries the personal link (DECIDING
  // rule 34), so the card neither says one went nor offers "Send it again"; an address it types waits for a
  // 6-digit code (the owner's decision of 16 October 2026, D3). A cookie read, only for a viewer the card shows to.
  const byNameOnly = stay && stay.kind !== "hidden" && emailEnabled() ? await nameOnly(me) : false;
  // Right under it, while they have no level: "Your level?" in one tap. A ranged match asked at the join already.
  const askLevel = Boolean(me) && askLevelAfterJoin({ seated: isMember || isWaitlisted, level: me?.level ?? null, ranged, organiser: viewer.isCreator, open: !cancelled && !over });
  // Only a chat player's calendar needs the feed, and only its key costs a read (the personal token, when it is not on the row yet).
  const stayFeed = me && stay?.kind === "reached" && stay.calendar === "feed" ? feedLinks(base, await feedKeyFor(db, me), locale) : null;
  // The match's one share: a card in the page with one WhatsApp button and the message that fits the state
  // (`shareMessage`): the held players the plain link fills (the organiser's view only), the open spots, the
  // line-up when full, the result card after the match. Telegram, Copy, the QR and the story image send the
  // same message from "Other ways to share" under it. The match's own link, never a personal one, because a
  // message in a group can be forwarded. It was a button in a bar fixed to the foot of the screen from 9 November
  // 2026, until the owner, 25 November 2026: "remove the floating whatsapp share, its not good design".
  const shareFacts = { over, result: result ? { line: result.line, url: resultCardUrl } : null, heldNames: heldMsg?.names ?? [], spots: spotsLeft };
  const moment = cancelled ? null : shareMoment(shareFacts);
  const oneShareText = moment
    ? shareMessage(t as unknown as (key: string, values?: Record<string, string | number>) => string, {
        ...shareFacts,
        locale,
        url,
        day,
        time,
        venue: shareVenue,
        when: formatWeekdayTime(ev.startsAt, ev.tz, locale),
        venueName: ev.venueName,
        names: lineupNames(lineSeats),
        capacity: ev.capacity,
        held: heldSeats(lineSeats),
        waitlist: ev.whenFull === "waitlist",
      })
    : null;
  // The link the message carries: the result card's after the match, else the match's own.
  const oneShareUrl = moment === "result" ? resultCardUrl : url;
  // WhatsApp's green while sharing is the viewer's job: the organiser's open or held places, and a player's
  // result (the organiser's after-match primary is "Play again"). A grey button for everybody else, so a
  // visitor's one lime Join stands alone.
  const shareStrong = (viewer.isCreator || isMember) && (moment === "held" || moment === "open" || (moment === "result" && !viewer.isCreator));
  // Where the page has something to share: before the match, and after it once a result exists.
  const shareCard = oneShareText ? <MatchShare url={oneShareUrl} text={oneShareText} label={t(moment === "result" ? "event.shareResult" : moment === "full" ? "event.tellGroup" : "event.shareInvite")} strong={shareStrong} story={moment === "result" ? null : `/${code}/story`} image={moment === "result" && resultCard ? resultCard.image : undefined} extra={waJoin && moment !== "result" ? (
    <div className="rounded-2xl bg-card px-4 py-3">
      <div className="text-sm font-bold">{t("wa.handoff")}</div>
      <p className="mt-1 text-xs text-muted">{t("wa.handoffHelp")}</p>
      <div className="mt-2 truncate text-xs text-faint">{waJoin}</div>
      <CopyButton value={waJoin} label={t("wa.copy")} className="btn-ghost btn-sm mt-2" />
    </div>
  ) : null} /> : null;
  // The names the one share asks to tap their name, and the held players it leaves out, under the line-up, five names and then "N more".
  const listOf = (all: readonly string[]) => {
    const { shown, more } = unreachedLine(all);
    return new Intl.ListFormat(locale, { type: "conjunction" }).format([...shown, ...(more ? [t("creator.unreachedMore", { count: more })] : [])]);
  };
  // The organiser's own seat: "Give up my place" in Organizer tools, with the question the bar's Leave asked.
  const organiserLeave =
    viewer.isCreator && joinState === "leave"
      ? { question: fixedPairs && myPartner ? t(partnerGoes ? "pairs.leaveWithName" : "pairs.leaveKeepsPartner", { name: myPartner.player?.displayName ?? myPartner.invitedName ?? "" }) : t("event.leaveConfirm") }
      : null;
  // Under a scored match's "Play again", "Turn this crew into a group" is not offered either: "Make it weekly" stood
  // there and is gone from this page (the owner, 26 November 2026: "Remove the make it weekly"), and the page
  // after a match keeps one next step.
  const playAgainOnScore = Boolean(playAgain && ev.type === "match");
  const parts = utcToZonedParts(ev.startsAt, ev.tz);
  const editInitial: EventFormValues = {
    type: ev.type,
    // Editing a match that exists: its people are already on the roster below.
    haveNames: "",
    title: ev.title ?? "",
    date: parts.date,
    time: parts.time,
    durationMinutes: parseMatchLength(ev.durationMinutes) ?? defaultLength(ev.type),
    tz: ev.tz,
    venueName: ev.venueName ?? "",
    venueMapUrl: ev.venueMapUrl ?? "",
    court: ev.court ?? "",
    note: ev.note ?? "",
    capacity: ev.capacity,
    whenFull: ev.whenFull,
    courts: ev.courts,
    pointsPerMatch: ev.pointsPerMatch,
    gamesTo: ev.gamesTo,
    levelMin: ev.levelMin,
    levelMax: ev.levelMax,
    levelVerifiedOnly: ev.levelVerifiedOnly,
    category: cleanCategory(ev.category),
    ageMin: cleanAgeMin(ev.ageMin),
    myLevel: creator.level,
    publicListing: ev.publicListing,
    format: ev.format ?? "americano",
    fixedPairs: ev.fixedPairs,
    bookingUrl: ev.bookingUrl ?? "",
    cost: ev.cost ?? "",
    payNote: ev.payNote ?? "",
  };
  const venueOptions = venues.map((v) => ({ name: v.name, mapUrl: v.mapUrl, where: v.where, country: v.country, province: v.province, courts: v.courts, courtNames: v.courtNames }));
  const inviteTextTemplate = t("shareText.invite", { name: "__NAME__", day, time, venue, url: "__URL__" });
  const nudgeTextTemplate = t("shareText.nudge", { name: "__NAME__", day, time, venue, url: "__URL__" });
  // A pair that waits says so: "I saved you a spot" would not be true yet.
  const waitingInviteTemplate = t("pairs.shareWaiting", { name: "__NAME__", day, time, venue, url: "__URL__" });

  const slotRow = (s: SlotWithPlayer, index: number, isWaitlist = false) => {
    const name = s.player?.displayName ?? s.invitedName ?? "";
    const isMe = Boolean(me && s.playerId === me.id);
    const isOrganizer = s.playerId === ev.creatorPlayerId;
    const occupiedSlot = isOccupied(s);
    const inviteHref = s.inviteCode ? inviteUrl(base, code, s.inviteCode) : undefined;
    const stale = s.status === "invited" && Boolean(s.invitedAt) && now.getTime() - s.invitedAt!.getTime() > 24 * 3600 * 1000;
    const tappable = !occupiedSlot && s.status !== "invited";
    // A place of the line-up of a match that is over, in the seven days it can be put right (`fixRights`):
    // its control sits at the end of the row, and its form opens under it.
    const fixRow = fixing && !isWaitlist;
    return (
      // A row of the list, as in the iPhone's Contacts: a hairline between rows (the list's `divide-y`), no box.
      // An open place and a held one were dashed boxes inside the card; the words and the grey avatar say it now.
      <li key={s.id} className="py-3">
        {/* Wraps, so a held row's doors panel (`basis-full`) drops under the name and its button. */}
        <div className="flex flex-wrap items-center gap-3">
          {!tappable && (
            <span className={`inline-grid h-9 w-9 shrink-0 place-items-center rounded-full text-sm font-bold ${occupiedSlot ? "bg-fill text-ink" : "border border-dashed border-line-strong text-muted"}`}>
              {occupiedSlot ? name.slice(0, 1).toUpperCase() : isWaitlist ? index + 1 : "·"}
            </span>
          )}
          <div className="min-w-0 flex-1">
            {occupiedSlot ? (
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <span className="truncate font-bold">{name}</span>
                <LevelChip level={s.player?.level} verified={s.player ? isLevelVerified(s.player) : false} />
                {isMe && <span className="chip-open">{t("common.you")}</span>}
                {isOrganizer && <span className="chip-muted">{t("common.organizer")}</span>}
                {s.status === "confirmed" && !over && <span className="chip-live">{t("event.confirmed")}</span>}
                {viewer.isCreator && didBounce(s.player?.email) && (
                  <span className="chip-danger" data-testid="email-bounced-chip">
                    {t("creator.emailBounced")}
                  </span>
                )}
              </div>
            ) : s.status === "invited" ? (
              <div>
                <div className="font-bold">{t("event.reservedFor", { name })}</div>
                {viewer.isCreator && s.playerId && pastIds.has(s.playerId) && (
                  <div className="text-xs font-semibold text-ok" data-testid="keeps-record">
                    ✓ {t("creator.keepsRecord", { name })}
                  </div>
                )}
                <div className="text-xs font-semibold text-warn">
                  {viewer.isCreator && didBounce(s.invitedEmail)
                    ? t("creator.inviteBounced")
                    : viewer.isCreator && optedOut(s.invitedEmail)
                    ? t("creator.inviteOptedOut")
                    : s.invitedEmail && emailEnabled()
                    ? viewer.isCreator && s.invitedAt
                      ? s.lastRemindedAt
                        ? t("creator.remindedAgo", { ago: relativeTime(s.lastRemindedAt, locale, now, ev.tz) })
                        : t("creator.inviteEmailedAgo", { ago: relativeTime(s.invitedAt, locale, now, ev.tz) })
                      : t("event.inviteSent")
                    : t("event.inviteNotAccepted")}
                </div>
              </div>
            ) : (
              <OpenSpot
                key={`${s.id}-${s.status}`}
                code={code}
                mode={cancelled || over ? "none" : viewer.isCreator ? "reserve" : !isWaitlist && joinState === "join" && !fixedPairs ? "join" : "none"}
                label={s.status === "declined" ? t("event.declinedOpen", { name }) : t("event.openSpot")}
                slotId={s.id}
                hasIdentity={Boolean(me)}
                rolodex={viewer.isCreator ? rolodexForBrowser(rolodex, { namesAlone }) : []}
                played={viewer.isCreator ? playedWithYou : []}
                past={viewer.isCreator ? pastAsk : []}
                spots={spotsLeft}
                emailEnabled={emailEnabled()}
                namesHere={namesHere}
                claimable={offer.names}
                held={heldNames}
                heldForMe={heldForMe}
                levelRange={ranged ? levelRange : null}
                myLevel={me?.level ?? null}
                myName={me?.displayName ?? null}
                backIn={backIn}
                asks={ranged && !myHeld ? { known: joinAsks(barLevel), verifiedOnly: ev.levelVerifiedOnly, waived: rangeWaived === "ok", rangeText: levelRangeText } : null}
              />
            )}
          </div>
          {occupiedSlot && offerOnRoster(s.playerId) && (
            <div className="shrink-0 text-right">
              <ThatsMeButton code={code} name={name} />
            </div>
          )}
          {/* Keyed by its kind: after a proof the row offers `mine`, and the doors panel and its answer go. */}
          {!occupiedSlot && heldRows.get(s.id) && <HeldRowButton key={heldRows.get(s.id)!.kind} code={code} offer={heldRows.get(s.id)!} doors={backIn} />}
          {fixRow && tappable && <FixOpenPlace code={code} slotId={s.id} rights={fix} played={fixPlayed} />}
          {fixRow && !tappable && <FixPlace code={code} slotId={s.id} name={name} rights={fix} tells={occupiedSlot && !isMe} played={fixPlayed} />}
          {viewer.isCreator && !cancelled && !over && occupiedSlot && !isOrganizer && s.status !== "invited" && <SlotActions code={code} slotId={s.id} kind="member" name={name} inline />}
        </div>
        {viewer.isCreator && !cancelled && !over && s.status === "invited" && (
          <SlotActions
            code={code}
            slotId={s.id}
            kind="invited"
            name={name}
            inviteUrl={inviteHref}
            phone={s.invitedPhone}
            forwardText={inviteHref ? inviteTextTemplate.replace("__NAME__", name).replace("__URL__", inviteHref) : undefined}
            nudgeText={inviteHref ? nudgeTextTemplate.replace("__NAME__", name).replace("__URL__", inviteHref) : undefined}
            stale={stale}
            emailedTo={emailedTo(s)}
            keepRecord={keepRecordFor(pastPlayers, s, idsHere)}
          />
        )}
      </li>
    );
  };

  // A fixed-pairs night's list (decision F): one row a pair, "Ana & Bo", and one row a player who came
  // alone, "Ana · Partner needed", with "Be their partner" for whoever can take the place beside them.
  const personName = (s: SlotWithPlayer) => s.player?.displayName ?? s.invitedName ?? "";
  const beforeRound1 = (tstate?.rounds.length ?? 0) === 0 && !cancelled && !over;
  // "Be their partner" only where `partnerAdmission` lets this viewer in: from what the page read already.
  const partnerAdmits = partnerOffered(ev, me, { organiser: viewer.isCreator, seated: isMember || isWaitlisted, waived: rangeWaived });
  const mySingleOnList = Boolean(fixedPairs && isMember && !myPartner);
  const unitRow = (u: SeatUnit<SlotWithPlayer>, isWaitlist = false) => {
    const seatsOf = u.kind === "pair" ? u.seats : [u.seat];
    const mine = Boolean(me && seatsOf.some((s) => s.playerId === me.id));
    const hasOrganizer = seatsOf.some((s) => s.playerId === ev.creatorPlayerId);
    const invited = seatsOf.find((s) => s.status === "invited");
    const person = (s: SlotWithPlayer) => (
      <span key={s.id} className="inline-flex items-center gap-1.5">
        <span className="font-bold">{personName(s)}</span>
        <LevelChip level={s.player?.level} verified={s.player ? isLevelVerified(s.player) : false} />
      </span>
    );
    // Singles on the same side of the line, for the organiser's "Pair with…".
    const others = u.kind === "single" ? seatUnits(isWaitlist ? waitlist : roster).flatMap((x) => (x.kind === "single" && x.seat.id !== u.seat.id ? [{ id: x.seat.id, name: personName(x.seat) }] : [])) : [];
    // "Be their partner": a single on the list, before round 1, for somebody who is not in a pair and has a place to sit.
    // Never on a reserved name: its link is for whoever gave it.
    // Only where the server lets this viewer in (`partnerAdmission`): a ranged night holds a newcomer to its range.
    const canBePartner = u.kind === "single" && u.seat.status !== "invited" && !isWaitlist && beforeRound1 && u.seat.playerId !== me?.id && !myPartner && (mySingleOnList || (!isMember && spotsLeft > 0)) && partnerAdmits;
    return (
      <li key={seatsOf[0].id} className="py-3" data-testid={u.kind === "pair" ? "pair-row" : "single-row"}>
        <div className="flex items-center gap-3">
          <span className="inline-grid h-9 w-9 shrink-0 place-items-center rounded-full bg-fill text-sm font-bold text-ink">{seatsOf.map((s) => personName(s).slice(0, 1).toUpperCase()).join("")}</span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              {u.kind === "pair" ? (
                <>
                  {person(u.seats[0])}
                  <span className="font-bold text-muted">&amp;</span>
                  {person(u.seats[1])}
                </>
              ) : (
                <>
                  {person(u.seat)}
                  <span className="text-sm font-semibold text-warn">· {t("pairs.partnerNeeded")}</span>
                </>
              )}
              {mine && <span className="chip-open">{t("common.you")}</span>}
              {hasOrganizer && <span className="chip-muted">{t("common.organizer")}</span>}
            </div>
            {invited && <div className="text-xs font-semibold text-warn">{t("event.reservedFor", { name: personName(invited) })} · {t("event.inviteNotAccepted")}</div>}
          </div>
        </div>
        {/* Whoever named the partner holds their link, and nobody else: the partner claims the spot by opening it. */}
        {invited?.inviteCode && mine && partnerGoes && !viewer.isCreator && !cancelled && !over && (
          <PartnerLink name={personName(invited)} url={inviteUrl(base, code, invited.inviteCode)} text={(invited.position > ev.capacity ? waitingInviteTemplate : inviteTextTemplate).replace("__NAME__", personName(invited)).replace("__URL__", inviteUrl(base, code, invited.inviteCode))} />
        )}
        {canBePartner && <BePartnerButton code={code} slotId={u.seat.id} hasIdentity={Boolean(me)} />}
        {/* The organiser: split or pair before round 1, a partner off by name; a reserved name keeps its forward-and-cancel, a single its remove. */}
        {viewer.isCreator && !cancelled && !over && (
          <PairTools code={code} slotId={seatsOf[0].id} kind={u.kind} singles={others} canPair={beforeRound1} removable={u.kind === "pair" ? u.seats.filter((s) => isOccupied(s) && s.playerId !== ev.creatorPlayerId).map((s) => ({ id: s.id, name: personName(s) })) : []} />
        )}
        {viewer.isCreator &&
          !cancelled &&
          !over &&
          seatsOf
            .filter((s) => s.status === "invited" || (u.kind === "single" && isOccupied(s) && s.playerId !== ev.creatorPlayerId))
            .map((s) => {
              const href = s.inviteCode ? inviteUrl(base, code, s.inviteCode) : undefined;
              const name = personName(s);
              return (
                <div key={s.id}>
                  <SlotActions
                    code={code}
                    slotId={s.id}
                    kind={s.status === "invited" ? "invited" : "member"}
                    name={name}
                    inviteUrl={href}
                    phone={s.invitedPhone}
                    forwardText={href ? inviteTextTemplate.replace("__NAME__", name).replace("__URL__", href) : undefined}
                    nudgeText={href ? nudgeTextTemplate.replace("__NAME__", name).replace("__URL__", href) : undefined}
                    stale={s.status === "invited" && Boolean(s.invitedAt) && now.getTime() - s.invitedAt!.getTime() > 24 * 3600 * 1000}
                    emailedTo={emailedTo(s)}
                  />
                </div>
              );
            })}
      </li>
    );
  };

  // Resolve async Server Components before returning <main> so no lazy Flight child sits inside a host element
  // (prevents React 19 replayBeginWork error 418, guarded by tests/rules.test.ts).
  const header = await Header({});
  const [matchReelEl, matchNumbersEl, returningEl, filmCardEl, activityFeedEl, footer] = await Promise.all([
    reel?.kind === "ready" ? MatchReel({ reel: reel.view, code, keptUntil: formatEventDayLong(reel.view.keptUntil, ev.tz, locale) }) : Promise.resolve(null),
    MatchNumbers({ rows: numbers }),
    !me && !joinFormHere ? ReturningPlayer({ collapsed: true }) : Promise.resolve(null),
    ev.type === "match" && !cancelled && !started && canPlayAgain ? FilmCard({ code }) : Promise.resolve(null),
    ActivityFeed({ items: detail.activity, viewerId: me?.id ?? null }),
    Footer({ signedInVia: me?.telegramId ? "telegram" : "none" }),
  ]);

  return (
    <>
      <SourceTag source={source} />
      {header}
      {/* No scroll anchoring, as on the share page: on Chromium the join grew the hero by "Stay updated" while the
          line-up held the anchor, so the page moved 310 px and the card ended above the screen (15 October 2026).
          Safari has none, so Chromium now does what Safari did. A live night keeps it: AutoRefresh renders it
          again every 20 seconds, and the reader stays where they were. */}
      <main className={`mx-auto flex w-full max-w-xl flex-col gap-4 px-4 pt-2${liveNight ? "" : " [overflow-anchor:none]"}`}>
        {/* Hero */}
        <section className={`card overflow-hidden ${cancelled ? "opacity-80" : ""}`}>
          <div className="flex flex-wrap items-center gap-2">
            <span className={statusChip.cls}>{statusChip.label}</span>
            {levelChip && <span className="chip-muted">{levelChip}</span>}
            {levelChip && ev.levelVerifiedOnly && <span className="chip-muted">✓ {t("levelCheck.chip")}</span>}
            {forChip && (
              <span className="chip-muted" data-testid="tag-chip">
                {forChip}
              </span>
            )}
            {group && (
              <Link href={`/g/${group.code}`} prefetch={false} className="chip-muted hover:bg-line">
                {t("group.partOf", { name: group.name })}
              </Link>
            )}
            {ev.publicListing && ev.venueSlug && ev.venueName && (
              <Link href={`/v/${ev.venueSlug}`} prefetch={false} className="chip-muted hover:bg-line">
                {t("venue.listed", { venue: ev.venueName })}
              </Link>
            )}
          </div>
          <h1 className="mt-3 text-[1.75rem] font-extrabold leading-tight tracking-tight">{title}</h1>
          {night && (
            <div className="mt-2 flex flex-wrap gap-1.5" data-testid="night-chips">
              <span className="chip-muted">{t("americano.chipPlayers", { count: occupied, capacity: ev.capacity })}</span>
              {formatName && <span className="chip-muted">{formatName}</span>}
              {fixedPairs && <span className="chip-muted">{t("pairs.fixed")}</span>}
              {ev.gamesTo ? <span className="chip-muted">{t("americano.chipGames", { n: ev.gamesTo })}</span> : ev.pointsPerMatch ? <span className="chip-muted">{t("americano.chipPoints", { n: ev.pointsPerMatch })}</span> : null}
              {night.rounds && <span className="chip-muted">{t("americano.chipRounds", { n: night.rounds })}</span>}
              <span className="chip-muted">{t("americano.chipCourts", { n: night.courts })}</span>
              <span className="chip-muted">{t("americano.chipEnds", { time: formatEventTime(eventEnd(ev), ev.tz, locale) })}</span>
            </div>
          )}
          {/* How long the court is booked, beside the start: a player could not tell whether a match was 60 or 90
              minutes (25 September 2026). The zone is one muted line under it; "Starts tomorrow" went, because the
              day says it and the chip says when it is on (the owner, 25 November 2026: "too much text! in different
              sizes"). Once the match is over or called off, the time is one line, so the reel and the result lead. */}
          {over || cancelled ? (
            <div className="mt-2 text-[0.9375rem] text-muted">
              {day} · {time}
              <span data-testid="match-length">
                {" "}
                {t("event.until", { time: formatEventTime(eventEnd(ev), ev.tz, locale) })} · {t("event.minutes", { minutes: ev.durationMinutes })}
              </span>
            </div>
          ) : (
            <div className="mt-4 flex items-end gap-3">
              <div className="text-5xl font-extrabold tracking-tighter tabular-nums">{time}</div>
              <div className="pb-1">
                <div className="text-lg font-bold leading-tight">{formatEventDayLong(ev.startsAt, ev.tz, locale)}</div>
                <div className="text-[0.9375rem] leading-snug text-muted">
                  <div data-testid="match-length">
                    {t("event.until", { time: formatEventTime(eventEnd(ev), ev.tz, locale) })} · {t("event.minutes", { minutes: ev.durationMinutes })}
                  </div>
                  <div>{tzLabel(ev.startsAt, ev.tz, locale)}</div>
                </div>
              </div>
            </div>
          )}
          <div className="mt-4 flex items-center justify-between gap-3 border-t border-line pt-3">
            <div className="min-w-0">
              {/* Two lines before it is cut: the court is the end of the line, and one line cut "WAREHAUS.club · Co…" at 390 px. */}
              <div className={`line-clamp-2 break-words font-bold ${ev.venueName ? "" : "text-muted"}`} data-testid="venue-line">
                <KeepTogether parts={venue.split(" · ")} />
              </div>
              <div className="text-[0.9375rem] text-muted">{t("event.organizedBy", { name: creator.displayName })}</div>
            </div>
            <div className="flex shrink-0 gap-1.5">
              {ev.bookingUrl && !invite && (
                <a href={ev.bookingUrl} target="_blank" rel="noopener noreferrer" className="btn-ghost btn-sm px-2">
                  {detectPlatform(ev.bookingUrl) ? t("club.bookOn", { platform: detectPlatform(ev.bookingUrl)!.name }) : t("event.openBooking")}
                </a>
              )}
              {ev.venueMapUrl && (
                <a href={ev.venueMapUrl} target="_blank" rel="noopener noreferrer" className="btn-ghost btn-sm px-2">
                  {t("event.openMap")}
                </a>
              )}
            </div>
          </div>
          {/* A pasted booking's invitation (the owner, 11 October 2026: "Only made-to-share links"): a
              plain link the player's browser opens, apart from the court's booking page (rule 36). */}
          {invite && !cancelled && !over && (
            <p className="mt-3 text-sm">
              <a href={invite.url} target="_blank" rel="noopener noreferrer" className="link font-semibold" data-testid="join-booking">
                {t("event.joinBooking", { platform: invite.platform.name })}
              </a>
            </p>
          )}
          {ev.cost && (
            <p className="mt-3 text-[0.9375rem]">
              {t("event.costPerPlayer", { cost: ev.cost })}
              {ev.payNote && <span className="text-muted"> · {ev.payNote}</span>}
            </p>
          )}
          {ev.note && <p className="mt-3 whitespace-pre-line text-[0.9375rem] text-muted">{ev.note}</p>}
          {(booked || canMarkBooked) && !cancelled && (
            <CourtBooking code={code} book={prepared ? { url: prepared.url, checkout: prepared.prepared === "checkout" ? (platformById(prepared.platform)?.name ?? prepared.platform ?? "") : null } : null} slotLine={slotLine} booked={booked ? { name: booked.name } : null} canMark={canMarkBooked} />
          )}
          {wrongManage && !viewer.isCreator && (
            <p className="mt-4 rounded-2xl bg-warn-soft px-4 py-3 text-sm font-semibold" role="status" data-testid="manage-wrong">
              {t("creator.manageWrong")}
            </p>
          )}
          {cancelled && (
            <div className="mt-4 border-t border-line pt-3">
              <div className="font-bold text-danger">{t("event.cancelled")}</div>
            </div>
          )}
          {!cancelled && over && detail.scores.length === 0 && ev.type === "match" && (
            <div className="mt-4 border-t border-line pt-3">
              <div className="font-bold">{t("event.past")}</div>
            </div>
          )}
          {me && stay && stay.kind !== "hidden" && (
            <StayUpdated
              code={code}
              member={isMember}
              invited={isMember && emailEnabled() && !byNameOnly}
              byName={byNameOnly}
              request={requested}
              email={emailEnabled() ? me.email : null}
              state={stay}
              links={{
                whatsapp: stay.kind === "ask" && stay.choices.includes("whatsapp") ? bindLink(me, code) : null,
                telegram: stay.kind === "ask" && stay.choices.includes("telegram") ? bindDeepLink(me, code) : null,
              }}
              feed={stayFeed ? { webcal: stayFeed.webcal, google: stayFeed.google } : null}
            />
          )}
          {/* One ask at a time after a join: while "Stay updated" still asks for a channel, the level waits
              until the player saves one, on this visit or a later one. A player who never saves a channel is
              not asked the level here (My matches still has it). Eight buttons at once left the channel ask,
              the one that reaches the player, competing. */}
          {me && askLevel && !(stay && stay.kind === "ask") && <LevelAfterJoin playerId={me.id} />}
          {rememberSession && <RememberPhone offer={rememberOffer} />}
          {hintAsk && <WelcomeBack code={code} doors={backIn} />}
        </section>

        {creatorBanner && isTournament && (
          <a href="#score" className="flex items-center justify-between rounded-2xl border border-accent bg-accent-soft px-4 py-3 font-bold">
            <span>{isTournament && waitingRound ? t("creator.scoreReminderTournament", { n: waitingRound }) : t("creator.scoreReminderBanner")}</span>
            <span>→</span>
          </a>
        )}

        {/* The reel leads once it is ready: after a filmed match it is what everybody opens the page for (a player,
            24 November 2026: "the reel once ready should probably move up"). */}
        {matchReelEl}
        {/* "Make a new reel": a reel that plays can be made again by a player of the match or its organiser, in the same
            two weeks (the owner, 26 November 2026: "Erik will redo the reel"). Folded, and directly under the reel it
            replaces (the owner, the same day, of its first place lower down: "makes no sense"). The reel plays until the
            new video is sent; then the bar and the new reel take its place. A reel that plays proves the match was
            filmed, so this door does not wait for the booked end. */}
        {me && now.getTime() - ev.startsAt.getTime() <= REEL_SEND_DAYS * 86_400_000 && reel?.kind === "ready" && (viewer.isCreator || isSeated(detail, me.id)) && (
          // `id`: the posting page of "Share to TikTok" links here for a reel made before TikTok sharing.
          <details id="reel-again" className="card scroll-mt-4" data-testid="reel-again">
            <summary className="cursor-pointer font-semibold">{t("reel.againOpen")}</summary>
            <p className="mt-2 text-[0.9375rem] text-muted">{t("reel.againNote")}</p>
            <div className="mt-3">
              <ReelSend code={code} started={false} canUpload={Boolean(reelUploadUrl() && passportKeys())} failed={false} teams={reelTeams(roster, t("reel.teamOne"), t("reel.teamTwo"))} musicBase={reelUploadUrl()} auto={autoReel} again drive={Boolean(googleDriveKeys() && reelUploadUrl() && passportKeys())} driveWhy={driveWhy} />
            </div>
          </details>
        )}
        {/* A visitor after the end gets the panel only once it holds a score: its one line for them was "Only players in this match can enter the score". */}
        {showScore && (detail.scores.length > 0 || perm.allowed || after.scoreReason) && (
          <ScorePanel
            code={code}
            scores={detail.scores.map((s) => ({ setNumber: s.setNumber, sideA: s.sideA, sideB: s.sideB }))}
            // While the line-up can be put right, the pairs may name a held place too: saving them seats it (`playHeldLocked`).
            players={scorePlayers(fixWindowOpen ? roster.filter((s) => isOccupied(s) || playsHeld(s, ev.capacity)) : participants)}
            canEdit={perm.allowed}
            reason={perm.allowed || !after.scoreReason ? null : perm.reason}
            locked={ev.scoreLockedByCreator}
            enteredBy={enteredBy}
            canPlayAgain={canPlayAgain}
            playAgain={playAgain}
            card={resultCard}
            playAgainQuiet={!viewer.isCreator}
            correctUntil={correctUntil}
            correction={correction}
          />
        )}
        {/* "Did you film it? Make the reel." (the owner's screen 3, and both ways to send the film, 23 November 2026).
            A signed-in player sends, once the match is over and for two weeks after it, so an old match does not ask
            for ever; a film that is here says so until the reel plays. */}
        {me && over && now.getTime() - ev.startsAt.getTime() <= REEL_SEND_DAYS * 86_400_000 && (reel?.kind === "none" || reel?.kind === "sending") && <ReelSend code={code} started={reel.kind === "sending"} canUpload={Boolean(reelUploadUrl() && passportKeys())} failed={reel.kind === "none" && reel.failed} linkFailed={reel.kind === "none" && reel.linkFailed === true} teams={reelTeams(roster, t("reel.teamOne"), t("reel.teamTwo"))} musicBase={reelUploadUrl()} auto={autoReel} drive={Boolean(googleDriveKeys() && reelUploadUrl() && passportKeys())} driveWhy={driveWhy} />}
        {/* The fast reel's job waits for who is who: a player of the match answers; anybody else sees that it waits. */}
        {reel?.kind === "working" && reel.progress.names && me && (viewer.isCreator || isSeated(detail, me.id)) ? (
          <ReelNames code={code} host={reel.progress.names.host} upload={reel.progress.names.upload} />
        ) : (
          reel?.kind === "working" && <ReelProgress pct={reel.progress.pct} readyBy={reel.progress.readyBy.toISOString()} step={reel.progress.step} waitingNames={Boolean(reel.progress.names)} />
        )}
        {reel?.kind === "here" && (
          <section className="card" data-testid="reel-here">
            <h2 className="text-lg font-extrabold">{t("reel.hereTitle")}</h2>
            <p className="mt-1 text-sm text-muted">{t(reel.source === "clips" ? (autoReel ? "reel.hereClipsAutoBody" : "reel.hereClipsBody") : reel.source === "upload" && autoReel ? "reel.hereAutoBody" : "reel.hereBody")}</p>
            {/* The job's first report turns this card into the bar: the page asks again until it comes. */}
            <AutoRefresh seconds={20} />
          </section>
        )}
        {/* "Watch highlights": the match video on YouTube, for the match's own players and organiser only (it shows their
            faces). From the start, as the rule allows (src/lib/domain/highlights.ts), like the court photo. */}
        {/* A YouTube link is asked for only where the reel host is off: with it, the reel lives on our own store (a
            player, 24 November 2026: "remove the asking for a youtube link since we'll host on Modal"). A link
            somebody already added still shows. */}
        {started && !cancelled && canPlayAgain && (ev.highlightsUrl || !reelUploadUrl()) && (
          <div className="px-1">
            <HighlightsLink code={code} url={ev.highlightsUrl ?? null} canRemove={Boolean(me && ev.highlightsUrl && (ev.highlightsBy === me.id || ev.creatorPlayerId === me.id))} />
          </div>
        )}
        {matchNumbersEl}
        {/* After the match the share led with the result card's message here, under the result and the reel. Off for now
            (`SHARE_CARD_AFTER_MATCH`): "Share the game results" under the card does the job (the owner, 26 November 2026). */}
        {over && SHARE_CARD_AFTER_MATCH && shareCard}
        {seriesRow && (
          <p className="px-1 text-sm text-muted" data-testid="series-line">
            <Link href={`/s/${seriesRow.slug}`} prefetch={false} className="link font-semibold">
              ↻ {t("series.partOf", { name: seriesRow.name })}
            </Link>
            {seriesNext && seriesNext.id !== ev.id ? ` · ${t("series.partOfNext", { date: formatEventDayLong(seriesNext.startsAt, seriesNext.tz, locale) })}` : ""}
          </p>
        )}
        {isTournament && tstate && (
          <AmericanoPanel
            code={code}
            format={tstate.format}
            isCreator={viewer.isCreator}
            canScore={viewer.isCreator || Boolean(me && participantIds.includes(me.id))}
            locked={ev.scoreLockedByCreator}
            started={started}
            cancelled={cancelled}
            pointsPerMatch={ev.pointsPerMatch}
            gamesTo={ev.gamesTo}
            courtNames={ev.courtNames ?? null}
            rotationLength={tstate.rotationLength}
            participantCount={fixedPairs ? 2 * pairCount : namedSlots.length}
            capacity={ev.capacity}
            night={night}
            fixedPairs={fixedPairs}
            rounds={tstate.rounds.map((r) => ({
              id: r.id,
              roundNumber: r.roundNumber,
              // A resting pair is written side by side: "Ana & Bo".
              resting: fixedPairs ? r.resting.flatMap((p, i) => (i % 2 === 0 ? [`${nameOf.get(p) ?? "?"} & ${nameOf.get(r.resting[i + 1]) ?? "?"}`] : [])) : r.resting.map((p) => nameOf.get(p) ?? "?"),
              matches: r.matches.map((m) => ({ id: m.id, court: m.court, a: [nameOf.get(m.a1) ?? "?", nameOf.get(m.a2) ?? "?"], b: [nameOf.get(m.b1) ?? "?", nameOf.get(m.b2) ?? "?"], sideA: m.sideA, sideB: m.sideB })),
            }))}
            standings={
              tstate.pairStandings
                ? tstate.pairStandings.map((r, i) => ({ key: seatOf.get(r.pair[0]) ?? `p${i}`, name: `${nameOf.get(r.pair[0]) ?? "?"} & ${nameOf.get(r.pair[1]) ?? "?"}`, rank: r.rank, points: r.points, played: r.played, wins: r.wins, diff: r.diff, level: null, court: r.court }))
                : tstate.standings.map((r, i) => ({ key: seatOf.get(r.playerId) ?? `p${i}`, name: nameOf.get(r.playerId) ?? "?", rank: r.rank, points: r.points, played: r.played, wins: r.wins, diff: r.diff, level: levelOf.get(r.playerId) ?? null, court: "court" in r ? r.court : null }))
            }
            canPlayAgain={canPlayAgain}
            playAgain={playAgain}
            cardHref={`/${code}/card`}
            checkIn={checkIn}
          />
        )}
        {/* Live: scores typed on one phone appear on the others. Paused while the tab is hidden, gone once the scores are final or the booking is over. */}
        {liveNight && <AutoRefresh seconds={20} />}
        {canMakeSeries && <SeriesDoor code={code} suggestedName={ev.title ?? `${ev.venueName ?? "Padel"} ${weekdayName(ev.startsAt, ev.tz, locale)} Open`} suggestedCapacity={ev.capacity} />}

        {/* Players: after the end, for the organiser and the players only (`afterMatchView`), and for a signed-in
            viewer the line-up fix still lets in. Before the end the line-up is where anybody joins. */}
        {after.lineup && (
        <section className="card">
          {/* "3/4 players · 1 place held for Alberto": a held place is named here, so "Full" is not the only hint (the owner, 12 October 2026). */}
          <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
            {/* After the end the count says nothing (everybody played): the list is "Who played" (the owner, 26 November 2026: "4/4 Players sounds weird"). */}
            <h2 className="text-lg font-extrabold">{over && !cancelled ? t("event.whoPlayed") : t("event.players", { count: occupied, capacity: ev.capacity })}</h2>
            {!cancelled && !over && (
              <span className="text-sm font-semibold text-muted" data-testid="count-line">
                {countParts(lineSeats)
                  .map((p) => t(p.key, p.values))
                  .join(" · ")}
              </span>
            )}
          </div>
          {fixing && (
            <p className="mt-1 text-xs text-faint" data-testid="fix-help">
              {t("event.fixHelp", { when: `${formatEventDay(fixEnds, ev.tz, locale)} ${formatEventTime(fixEnds, ev.tz, locale)}` })}
            </p>
          )}
          <ul className="mt-1 flex flex-col divide-y divide-line">{fixedPairs ? [...rosterUnits.map((u) => unitRow(u)), ...roster.filter((s) => s.status === "empty" || s.status === "declined").map((s, i) => slotRow(s, i))] : roster.map((s, i) => slotRow(s, i))}</ul>
          {/* Pending approvals first, then the one message for the held places (the owner's decision A of 6 November 2026). */}
          {pendingRequests.length > 0 && (
            <JoinRequests code={code} waitlist={ev.whenFull === "waitlist"} items={pendingRequests.map((r) => ({ id: r.id, name: r.player?.displayName ?? "?", level: r.level ?? r.player?.level ?? null, ago: relativeTime(r.createdAt, locale, now, ev.tz) }))} />
          )}
          {/* The one share's held players, and the ones it leaves out, as words (the owner, 9 November 2026: the
              separate box and its own WhatsApp went; the bar's share is the held players' message). */}
          {heldMsg && heldMsg.names.length > 0 && !cancelled && (
            <div className="mt-3 flex flex-col gap-1 text-sm text-muted" data-testid="held-message">
              <p>{t("creator.heldInShare", { names: listOf(heldMsg.names) })}</p>
              {heldMsg.others.length > 0 && <p data-testid="held-message-not">{t("creator.heldMessageNot", { names: listOf(heldMsg.others), count: heldMsg.others.length })}</p>}
            </div>
          )}
          {/* "Kicksmash can't reach Tim and Adrian. Send the match link to them too." (DECIDING rule 7): words, beside the share they point to. */}
          {unreached && !cancelled && (
            <p className="mt-3 text-sm text-muted" data-testid="unreached">
              {unreached}
            </p>
          )}
          {(!me || (ranged && me.level == null)) && joinState === "join_waitlist" && (
            <JoinInline code={code} label={t("event.joinWaitlist")} hasIdentity={Boolean(me)} levelRange={ranged ? levelRange : null} myLevel={me?.level ?? null} namesHere={namesHere} claimable={offer.names} held={heldNames} backIn={backIn} />
          )}
          {waitlist.length > 0 && (
            <>
              <h3 className="mt-5 text-sm font-extrabold uppercase tracking-wider text-muted">{t("event.waitlist")}</h3>
              <ul className="mt-1 flex flex-col divide-y divide-line">{fixedPairs ? seatUnits(waitlist).map((u) => unitRow(u, true)) : waitlist.map((s, i) => slotRow(s, i, true))}</ul>
            </>
          )}
          {/* A held player on a full match reads the way in that is theirs, the button on their row, not "Ask the organizer". */}
          {joinState === "full" && !viewer.isCreator && <p className="mt-4 text-sm text-muted">{t(heldRows.size > 0 ? "event.fullHeldHelp" : "event.fullHelp")}</p>}
          {offer.fold && ![...roster, ...waitlist].some((s) => s.playerId === offer.fold!.id) && <ThatsMeLine code={code} name={offer.fold.name} />}
          {/*
            A friend's link in a chat opens in the phone's default browser (WhatsApp's own browser is
            only for the buttons of business templates), and that browser may not be the one the
            player first joined in: another app's browser, the home-screen icon on an iPhone, Chrome
            beside Safari, another phone. Each keeps its own cookies, so the page asks "What's your
            name?" and somebody who has played before becomes a second row with none of their matches
            on it. In one week 29 players arrived and 3 joined anything, and 15 of 55 rows were a name
            that already existed. "That's me" on the roster is the way back for a record with nothing
            to prove it (DECIDING rule 34); this fold is the way for one that can prove itself. Closed
            by default, so a real first-timer reads one line and the name field above is untouched.
            Since 12 October 2026 (passkeys, DECIDING rule 39) the same doors stand open under the name
            field of the join form itself (`BackInHelp`), so this fold stays only where the page has no
            join form for this viewer. Where it has one, a closed line stands here instead, "Played before?
            Sign in", which opens the join form and its help: a player seated from another browser needs
            no Join to find the way back in.
          */}
          {!me && !joinFormHere && <div data-testid="event-back-in">{returningEl}</div>}
          {joinFormHere && <BackInOpener label={t("identity.backInOpen")} doorsOn={Boolean(backIn?.email || backIn?.telegram)} />}
          {/* Back from Telegram: the button lives in the join form, which is closed on load, so the return is read here. */}
          {joinFormHere && backIn?.telegram && <TelegramReturn authUrl={backIn.telegram.authUrl} />}
          {/* One email switch for the organiser, in Organizer tools: both wrote the same setting (the owner, 9 November 2026). */}
          {me && me.email && (isMember || isWaitlisted) && !viewer.isCreator && !cancelled && !over && emailEnabled() && (
            <div className="mt-5 border-t border-line pt-4">
              <EmailField initial={me.email} mode="me" code={code} title={t("event.yourEmail")} emailEnabled={emailEnabled()} notifyOn={me.emailNotifications} />
            </div>
          )}
          {pushHere && (
            <div className="mt-4 border-t border-line pt-4">
              <PushToggle vapidPublicKey={vapidPublicKey()} subscribed={hasPush} plain />
            </div>
          )}
          {!group && me && (viewer.isCreator || isMember) && !cancelled && participants.length >= 2 && !playAgainOnScore && <CreateGroupButton code={code} suggestions={groupNameSuggestions(locale, code)} />}
          {crewChat && !cancelled && (
            <a href={crewChat} target="_blank" rel="noopener noreferrer" className="btn-secondary mt-4 w-full whitespace-normal leading-snug" data-testid="crew-telegram-join">
              {t("group.telegramJoin")}
            </a>
          )}
        </section>
        )}

        {!over && shareCard}

        {/* "Film this match. Get a reel.": before the start, for the match's own players and organiser (the owner's
            screen 1 of the reel flow, 22 November 2026). The four instructions are on /film. */}
        {filmCardEl}

        {viewer.isCreator && (
          <CreatorPanel
            code={code}
            initial={editInitial}
            venues={venueOptions}
            creatorEmail={creator.email}
            creatorNotify={creator.emailNotifications}
            banter={creator.banter}
            emailEnabled={emailEnabled()}
            manageUrl={organiserManageUrl}
            isCancelled={cancelled}
            isOver={over}
            paste={!cancelled && !over ? { namesHere, spots: spotsLeft, past: pastAsk } : null}
            leave={organiserLeave}
            levels={ev.scoreLockedByCreator && !cancelled && levelCandidates.length > 0 ? <ConfirmLevels code={code} players={levelCandidates} row /> : null}
            listOnBoard={!ev.publicListing && ev.venueSlug && ev.venueName && !cancelled && !over ? <ListOnBoard code={code} venue={ev.venueName} className="btn-ghost btn-sm max-w-full whitespace-normal px-0 text-left leading-snug [overflow-wrap:anywhere]" /> : null}
          />
        )}

        {forms.player && (
          <section className="card" data-testid="player-edit">
            <EditMatch code={code} initial={editInitial} venues={venueOptions} startLocked={startLocked} playerFields />
          </section>
        )}

        {activityFeedEl}

        {/* For a visitor only: the organiser and the players have "Play again" (the owner, 9 November 2026, one primary). */}
        {(cancelled || over) && !viewer.isCreator && !isMember && (
          <Link href="/" className="btn-primary w-full">
            {t("event.createYourOwn")}
          </Link>
        )}
        {/* A cost named means somebody has to chase it. Everyone sees the same list instead. */}
        {ev.cost && (isMember || viewer.isCreator) && payments.length > 0 && (
          <MatchPayments code={ev.code} cost={ev.cost} rows={payments} isOrganiser={viewer.isCreator} mySlotId={mySeatPaid} />
        )}
      </main>
      {/* "Tell us what should change" is the footer's, on every screen, and opens here in place. */}
      {footer}
      {autofill && <PasskeyAutofill options={autofill} />}
      <JoinBar
        code={code}
        state={joinState}
        hasIdentity={Boolean(me)}
        spotsLeft={spotsLeft}
        waitlistPosition={waitlistPosition}
        isTournament={ev.type === "tournament"}
        levelRange={ranged ? levelRange : null}
        rangeText={levelRangeText}
        myLevel={me?.level ?? null}
        organizerName={creator.displayName}
        verifiedOnly={ev.levelVerifiedOnly}
        verified={me ? isLevelVerified(me) : false}
        verifiers={verifierDTOs}
        asked={askedKeys}
        fixedPairs={fixedPairs}
        partnerName={myPartner ? (myPartner.player?.displayName ?? myPartner.invitedName ?? "") : null}
        partnerGoes={partnerGoes}
        pairsLocked={(tstate?.rounds.length ?? 0) > 0}
        organiser={viewer.isCreator}
        heldHint={!me && heldRows.size > 0}
        rangeWaived={rangeWaived}
        heldPlace={myHeld}
        openJoin={openJoin}
        namesHere={namesHere}
        claimable={offer.names}
        held={heldNames}
        heldForMe={heldForMe}
        backIn={backIn}
      />
    </>
  );
}

export default withClientMessages(["americano", "calendar", "card", "common", "create", "creator", "errors", "event", "group", "identity", "level", "levelCheck", "pairs", "passport", "push", "reel", "score", "series", "share", "telegram", "venue"], EventPage);
