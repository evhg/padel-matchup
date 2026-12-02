/**
 * "Choose from Google Drive" (the owner, 2 December 2026: Drive, iCloud and Dropbox until Kicksmash has its own app; a
 * sign-in only once the player asks for a full reel). A Drive link shared with "anyone with the link" hits Google's daily
 * download limit for a large film; a download made as the player, with the narrow `drive.file` scope, does not.
 *
 * Google's own picker in an iframe fails in Safari on iOS 26 (Google's issue 490254121), so the picker runs inside the
 * sign-in itself: `trigger_onepick=true` on the authorize page, a full-page redirect that needs no third-party cookie
 * (Google's "desktop and mobile" picker guide, a beta). Google sends back `picked_file_ids` with the code. The code is
 * traded for a refresh token on the server (`src/lib/google/api.ts`); the reel host gets the file and that token for
 * the one download, and asks Kicksmash for a fresh access token when the hour runs out (`/api/google/drive/token`).
 * Pure.
 */

export const DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file";
export const AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth";
/** Why the callback sent the player back to the match page, as `?drive=<why>`. */
export type DriveWhy = "denied" | "expired" | "failed" | "nofile";
export const DRIVE_WHYS: readonly DriveWhy[] = ["denied", "expired", "failed", "nofile"];

const FILE_ID = /^[A-Za-z0-9_-]{20,100}$/;

/** Google's sign-in with the picker in it: the narrow scope, a refresh token (offline, consent), PKCE (S256). */
export function driveAuthorizeUrl(p: { clientId: string; redirectUri: string; state: string; codeChallenge: string }): string {
  const q = new URLSearchParams({
    client_id: p.clientId,
    redirect_uri: p.redirectUri,
    response_type: "code",
    scope: DRIVE_SCOPE,
    access_type: "offline",
    prompt: "consent",
    trigger_onepick: "true",
    include_granted_scopes: "false",
    state: p.state,
    code_challenge: p.codeChallenge,
    code_challenge_method: "S256",
  });
  return `${AUTHORIZE_URL}?${q.toString()}`;
}

/** The first file the player picked (`picked_file_ids`, comma-separated), or null. */
export function pickedFileOf(params: URLSearchParams): string | null {
  const raw = params.get("picked_file_ids") ?? "";
  const first = raw.split(",").map((s) => s.trim()).find((s) => FILE_ID.test(s));
  return first ?? null;
}

/** The Drive address of a picked file: the link the match keeps, as if the player had pasted it. */
export const driveFileUrl = (file: string): string => `https://drive.google.com/file/d/${file}/view`;

/** The `?drive=` reason of a match page address, or null. */
export const driveWhyOf = (v: unknown): DriveWhy | null => (typeof v === "string" && (DRIVE_WHYS as readonly string[]).includes(v) ? (v as DriveWhy) : null);
