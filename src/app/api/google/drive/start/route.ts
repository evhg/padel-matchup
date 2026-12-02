import { NextResponse, type NextRequest } from "next/server";
import { getDb } from "@/db";
import { isValidShareCode } from "@/lib/codes";
import { baseUrl, googleDriveKeys } from "@/lib/config";
import { driveAuthorizeUrl } from "@/lib/domain/googleDrive";
import { getEventByCode } from "@/lib/domain/queries";
import { driveRedirectUri } from "@/lib/google/api";
import { codeChallenge, cookieOptions, newDriveState, STATE_COOKIE, STATE_TTL_MS } from "@/lib/google/seal";
import { getSessionPlayer } from "@/lib/session";

export const dynamic = "force-dynamic";

/**
 * "Choose from Google Drive" starts here: `GET /api/google/drive/start?code=<match code>[&again=1]`, from the full reel's card on
 * the match page, so a player meets Google's sign-in only after asking for a full reel (the owner, 2 December 2026).
 * A player with no session, a match that is not there, or no Google keys goes back to the match page. Otherwise a fresh
 * sealed state cookie, then Google's sign-in with the picker in it (`driveAuthorizeUrl`).
 */
export async function GET(req: NextRequest) {
  const params = new URL(req.url).searchParams;
  const code = params.get("code") ?? "";
  if (!isValidShareCode(code)) return NextResponse.redirect(`${baseUrl()}/`, 302);
  const page = `${baseUrl()}/${code}`;
  const keys = googleDriveKeys();
  if (!keys) return NextResponse.redirect(page, 302);
  const db = await getDb();
  const [detail, me] = await Promise.all([getEventByCode(db, code), getSessionPlayer(db)]);
  if (!detail || !me) return NextResponse.redirect(page, 302);
  const state = newDriveState(code, new Date(), params.get("again") === "1");
  const res = NextResponse.redirect(driveAuthorizeUrl({ clientId: keys.clientId, redirectUri: driveRedirectUri(), state: state.nonce, codeChallenge: codeChallenge(state.verifier) }), 302);
  res.cookies.set(STATE_COOKIE, state.cookie, cookieOptions(STATE_TTL_MS / 1000));
  res.headers.set("cache-control", "no-store");
  return res;
}
