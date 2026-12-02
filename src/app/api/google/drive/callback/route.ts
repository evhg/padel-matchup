import { NextResponse, type NextRequest } from "next/server";
import { revalidatePath } from "next/cache";
import { getDb } from "@/db";
import { baseUrl, googleDriveKeys, passportKeys, reelUploadUrl } from "@/lib/config";
import { driveFileUrl, pickedFileOf, type DriveWhy } from "@/lib/domain/googleDrive";
import { reelFetchFailed, setReelLink } from "@/lib/domain/matchReel";
import { getEventByCode } from "@/lib/domain/queries";
import { exchangeDriveCode } from "@/lib/google/api";
import { checkDriveState, cookieOptions, STATE_COOKIE } from "@/lib/google/seal";
import { askHostToFetch } from "@/lib/reelHost";
import { getSessionPlayer } from "@/lib/session";

export const dynamic = "force-dynamic";

/**
 * Google sends the player back here: `GET /api/google/drive/callback?code&state&picked_file_ids`, or `?error`. The
 * registered redirect URI is exactly this address on https://kicksma.sh.
 *
 * The state must be the nonce of the sealed cookie that `/api/google/drive/start` set, within its ten minutes. The code
 * goes for a refresh token (server side, with the client secret and the PKCE verifier). The picked file becomes the
 * match's link, as if the player had pasted it (`setReelLink`), and the reel host fetches it as the player, with that
 * refresh token for this one download (`askHostToFetch`). The player lands on the match page, where the bar shows the
 * fetch; any failure lands there too, with `?drive=<why>`.
 */
export async function GET(req: NextRequest) {
  const url = new URL(req.url);
  const now = new Date();
  const state = checkDriveState(req.cookies.get(STATE_COOKIE)?.value, url.searchParams.get("state"), now);
  const go = (why: DriveWhy | null) => {
    const res = NextResponse.redirect(state.code ? `${baseUrl()}/${state.code}${why ? `?drive=${why}` : ""}` : `${baseUrl()}/`, 303);
    res.cookies.set(STATE_COOKIE, "", cookieOptions(0));
    res.headers.set("cache-control", "no-store");
    return res;
  };
  if (!googleDriveKeys() || !state.code) return go("failed");
  if (!state.ok || !state.verifier) return go("expired");
  if (url.searchParams.get("error")) return go("denied");
  const file = pickedFileOf(url.searchParams);
  if (!file) return go("nofile");
  const code = url.searchParams.get("code");
  if (!code || code.length > 1000) return go("failed");
  const got = await exchangeDriveCode(code, state.verifier);
  if (!got) return go("failed");
  const db = await getDb();
  const [detail, me] = await Promise.all([getEventByCode(db, state.code), getSessionPlayer(db)]);
  if (!detail || !me) return go("failed");
  const host = reelUploadUrl();
  const keys = passportKeys();
  if (!host || !keys) return go("failed");
  try {
    const link = await setReelLink(db, { eventId: detail.event.id, playerId: me.id, text: driveFileUrl(file), again: state.again === true, fetch: true });
    if (!link.fetch) return go("failed");
    const asked = await askHostToFetch(host, { token: link.fetch.token, source: { kind: "drive", file, refresh: got.refresh } }, keys);
    if (!asked) await reelFetchFailed(db, link.fetch.token);
    revalidatePath(`/${state.code}`);
    return go(asked ? null : "failed");
  } catch {
    return go("failed");
  }
}
