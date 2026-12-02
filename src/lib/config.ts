import { shareSwitchOn } from "@/lib/domain/tiktok";

export const APP_NAME = "Kicksmash";
export const APP_TAGLINE = "Padel match-up. No app, no account.";

export function baseUrl(): string {
  const raw =
    process.env.APP_BASE_URL ||
    process.env.NEXT_PUBLIC_APP_BASE_URL ||
    (process.env.VERCEL_PROJECT_PRODUCTION_URL ? `https://${process.env.VERCEL_PROJECT_PRODUCTION_URL}` : "") ||
    (process.env.VERCEL_URL ? `https://${process.env.VERCEL_URL}` : "") ||
    "http://localhost:3000";
  return raw.replace(/\/+$/, "");
}

/** Short public host shown in the UI (kicksma.sh). */
export function shortHost(): string {
  try {
    return new URL(baseUrl()).host;
  } catch {
    return "kicksma.sh";
  }
}

/**
 * The Telegram bot's public name.
 *
 * It is printed on the site and in the API's own documentation, so it is not a secret. It was a
 * Vercel variable *and* five hard-coded strings in this repository at the same time, and nothing
 * kept the two in step. The value lives here; the variable still wins, so a rename needs no
 * deployment, and `tests/config-one-home.test.ts` fails when a hard-coded copy drifts from it.
 *
 * `TELEGRAM_MINIAPP_SLUG` deliberately has no default here. A bot follows from its token, but a
 * Mini App exists only once somebody creates one in BotFather. A default turned "there is no Mini
 * App" into a link, and the bot's cards started pointing at a page that need not exist.
 */
export const TELEGRAM_BOT = "kicksmash_bot";

export const emailEnabled = () => Boolean(process.env.RESEND_API_KEY);

/**
 * The owner's Telegram id: the single route everything the owner has to see travels down —
 * feedback, the listening desk, uptime, production errors. It lives here rather than in the
 * listening desk because the health check has to be able to ask without pulling that desk in.
 */
export const ownerTelegramId = () => (process.env.TELEGRAM_OWNER_ID ? Number(process.env.TELEGRAM_OWNER_ID) : null);

/** Apex host without a leading www (kicksma.sh). */
export function apexHost(): string {
  return shortHost().replace(/^www\./, "");
}

/** book@<apex>: the address that answers a forwarded booking with the filled match form (src/lib/booking/bookMail.ts). */
export const bookAddress = () => `book@${apexHost()}`;

/** book@ can answer: inbound mail reaches the webhook (its signing secret) and Resend sends the answer (its key). Only then does a page name it. */
export const bookMailOpen = () => Boolean(process.env.RESEND_WEBHOOK_SECRET) && emailEnabled();

/**
 * The passkey in the autofill of the player's own name field (the owner, 28 October 2026), on unless
 * `PASSKEY_AUTOFILL` says "off": the kill switch. Off, no page carries its challenge, so no name field
 * asks the phone, and the sign-in answers a page's challenge `autofill_off`, so a page that was open
 * before ends its autofill; "Sign in with Face ID or fingerprint" keeps working (src/lib/passkeys/page.ts,
 * docs/OPERATING.md).
 */
export const passkeyAutofillOn = () => (process.env.PASSKEY_AUTOFILL ?? "").trim().toLowerCase() !== "off";

/**
 * Sender for all email. EMAIL_FROM wins; otherwise "Kicksmash <matches@<apex>>",
 * which works as soon as the domain is verified in Resend. Localhost falls back
 * to Resend's sandbox sender.
 */
export function emailFrom(): string {
  if (process.env.EMAIL_FROM) return process.env.EMAIL_FROM;
  const host = apexHost();
  if (!host || host.startsWith("localhost") || /^\d+\.\d+\.\d+\.\d+/.test(host)) return `${APP_NAME} <onboarding@resend.dev>`;
  return `${APP_NAME} <matches@${host}>`;
}

export const MATCH_CAPACITY = 4;
export const MAX_TOURNAMENT_CAPACITY = 64;
/*
 * How long a match lasts, and so when it is over and when the first score nudge goes, is the event's
 * own `duration_minutes`: `eventEnd` in src/lib/domain/matchLength.ts. There is no fixed length here
 * any more; a constant of two hours made every calendar invitation two hours long (30 September 2026).
 */
/** The second and last ask: the morning after, when the first one was missed in the evening. */
export const SECOND_SCORE_REMINDER_DELAY_MS = 18 * 60 * 60 * 1000;
/** Unconfirmed invitees with an email are reminded at this interval. */
export const INVITE_REMINDER_INTERVAL_MS = 24 * 60 * 60 * 1000;
/**
 * A spot that opens inside this window is worth telling people about. Further out the crew fills it
 * themselves and a push is only noise; the pain this answers is the drop-out nobody has time to replace.
 */
export const REFILL_WINDOW_MS = 48 * 60 * 60 * 1000;
/** …and not inside this, where nobody can reasonably get to the court in time. */
export const REFILL_MIN_NOTICE_MS = 90 * 60 * 1000;
/** How many people one freed spot may reach. Filling a court is not running a mailing list. */
export const REFILL_FANOUT_MAX = 40;
/**
 * Of those, how many may go by email. Resend's free tier sends a hundred emails a day
 * (docs/OPERATING.md), and one freed spot must not spend a tenth of it. The bot and push cost
 * nothing, so they keep the whole cap; past this, somebody who has only an address is not told.
 */
export const REFILL_EMAIL_MAX = 10;
/**
 * Of those, how many may go by WhatsApp. Each is a template Meta bills when it lands outside an open
 * window, so one freed spot pays for ten at most, as it spends ten emails at most. The day's own cap
 * (`WHATSAPP_TEMPLATES_PER_DAY`, src/lib/whatsapp/templates.ts) stands over this one.
 */
export const REFILL_WHATSAPP_MAX = 10;

/**
 * Where a player's match video goes: the address of the reel host's upload function
 * (`scripts/highlights/modal/serve.py`, `up`), https and no path. Not set: the match page offers the
 * link only. Read here and nowhere else (`tests/config-one-home.test.ts`).
 */
export function reelUploadUrl(): string | null {
  const raw = (process.env.REEL_UPLOAD_URL ?? "").trim();
  if (!raw) return null;
  try {
    const u = new URL(raw);
    return u.protocol === "https:" && !u.username && !u.search && !u.hash && (u.pathname === "/" || u.pathname === "") ? `https://${u.host}` : null;
  } catch {
    return null;
  }
}

/**
 * The Ed25519 pair that signs a level passport (`src/lib/domain/profile.ts`) and the ticket of a match
 * video's upload (`src/lib/domain/matchReel.ts`, under its own prefix). 64 hex each, or null: a copy with
 * no keys signs nothing. Read here so that a page which needs only the answer does not carry the
 * profile code: the match page went 25 KB over the weight a route may have when it imported them from there.
 */
export const passportKeys = (): { priv: string; pub: string } | null => {
  const priv = process.env.PASSPORT_PRIVATE_KEY;
  const pub = process.env.PASSPORT_PUBLIC_KEY;
  return priv && pub && /^[0-9a-f]{64}$/i.test(priv) && /^[0-9a-f]{64}$/i.test(pub) ? { priv, pub } : null;
};

/**
 * The TikTok app's key and secret ("Share to TikTok", the owner, 26 November 2026): Login Kit and the
 * Content Posting API. Both, or null: without them no page shows the button and every TikTok route
 * sends the player back to the reel. Read here and nowhere else; the secret never leaves the server.
 */
export const tiktokKeys = (): { clientKey: string; clientSecret: string } | null => {
  const clientKey = (process.env.TIKTOK_CLIENT_KEY ?? "").trim();
  const clientSecret = (process.env.TIKTOK_CLIENT_SECRET ?? "").trim();
  return clientKey && clientSecret ? { clientKey, clientSecret } : null;
};

/**
 * The Google app's OAuth client for "Choose from Google Drive" (the owner, 2 December 2026): a player who asks for a full
 * reel picks the film in Google's own picker, with the `drive.file` scope only. Null when either value is missing: then
 * no page shows the button and the routes send the player back.
 */
export const googleDriveKeys = (): { clientId: string; clientSecret: string } | null => {
  const clientId = (process.env.GOOGLE_OAUTH_CLIENT_ID ?? "").trim();
  const clientSecret = (process.env.GOOGLE_OAUTH_CLIENT_SECRET ?? "").trim();
  return clientId && clientSecret ? { clientId, clientSecret } : null;
};

/**
 * Whether the reel of this match shows "Share to TikTok": both TikTok values are set, and `TIKTOK_SHARE` is `on`
 * or a comma-separated list of match codes that holds this one (`shareSwitchOn`). The routes answer either way.
 * The app is in TikTok's sandbox until TikTok audits it, and there only the app's test users can sign in: any other
 * player would land on TikTok's error, so the button waits for this switch, and the list shows it to TikTok's
 * reviewer on a demo match only. `code` null (a page about no match) asks for `on`.
 */
export const tiktokShareOn = (code: string | null): boolean => shareSwitchOn(process.env.TIKTOK_SHARE, code) && tiktokKeys() !== null;
