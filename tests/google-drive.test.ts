import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { eq } from "drizzle-orm";
import { NextRequest } from "next/server";
import type { Db } from "@/db";
import { events, matchReels } from "@/db/schema";
import { DRIVE_SCOPE, driveAuthorizeUrl, driveFileUrl, driveWhyOf, pickedFileOf } from "@/lib/domain/googleDrive";
import { linkSourceOf, signUploadTicket } from "@/lib/domain/matchReel";
import { recordPlayedMatch } from "@/lib/domain/playedMatch";
import { checkDriveState, codeChallenge, newDriveState, STATE_COOKIE, STATE_TTL_MS } from "@/lib/google/seal";
import { makePlayer } from "./helpers/db";

// The callback and the start route read the session; the test says who is signed in.
const session = vi.hoisted(() => ({ id: null as string | null }));
vi.mock("@/lib/session", async (orig) => {
  const real = await orig<typeof import("@/lib/session")>();
  const { getPlayer } = await import("@/lib/domain/players");
  return { ...real, getSessionPlayer: async (db: Db) => (session.id ? getPlayer(db, session.id) : null) };
});
vi.mock("next/cache", () => ({ revalidatePath: () => undefined }));

// The owner, 2 December 2026: "Connect Google Drive" works in a web app, "Sign-in to kicksmash for the full reel is okay,
// but we shouldn't ask before the player is requesting a full reel". A Drive link of a 54 GB film had failed with Google's
// daily limit for shared links; a download made as the player does not meet it.
const KEYS = { priv: "8e634fbeffa64d5c4fcbdaa76e1aadaa388eeaa636cd8179f0d858311c321ab7", pub: "041adb0508a2d16a6e97203251a2a85ce6e30c2fa2ec6498fc1ddec242265447" };
const FILE = "1AbCdEfGhIjKlMnOpQrStUvWxYz012345";
const HOST = "https://reels.example.modal.run";
const NOW = new Date("2026-12-03T03:00:00Z");

let db: Db;
beforeAll(async () => {
  db = await (await import("@/db")).getDb();
});
beforeEach(() => {
  process.env.APP_BASE_URL = "https://kicksma.sh";
  process.env.GOOGLE_OAUTH_CLIENT_ID = "test-client.apps.googleusercontent.com";
  process.env.GOOGLE_OAUTH_CLIENT_SECRET = "test-secret";
  process.env.PASSPORT_PRIVATE_KEY = KEYS.priv;
  process.env.PASSPORT_PUBLIC_KEY = KEYS.pub;
  process.env.REEL_UPLOAD_URL = HOST;
  session.id = null;
});
afterEach(() => vi.unstubAllGlobals());

type Call = { url: string; init: RequestInit };
function fakeFetch(answer: (url: string, init: RequestInit) => Response): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", async (url: string | URL, init: RequestInit = {}) => {
    calls.push({ url: String(url), init });
    return answer(String(url), init);
  });
  return calls;
}
const json = (body: unknown, s = 200) => new Response(JSON.stringify(body), { status: s, headers: { "content-type": "application/json" } });
const withCookie = (url: string, cookie?: string) => new NextRequest(url, { headers: cookie ? { cookie: `${STATE_COOKIE}=${cookie}` } : {} });

async function played(tag: string) {
  const [ana, bo, cy, di] = await Promise.all(["Ana", "Bo", "Cy", "Di"].map((n) => makePlayer(db, `${n} ${tag}`)));
  const now = new Date();
  const m = await recordPlayedMatch(db, { startsAt: new Date(now.getTime() - 3 * 3600_000), tz: "Asia/Bangkok", durationMinutes: 90, teamA: [ana.id, bo.id], teamB: [cy.id, di.id], sets: [{ sideA: 6, sideB: 3 }], now });
  const [ev] = await db.select().from(events).where(eq(events.code, m.code));
  return { ev, ana };
}

describe("Google's sign-in with the picker in it", () => {
  it("asks for the narrow scope, a refresh token, PKCE and the picker, and nothing more", () => {
    const u = new URL(driveAuthorizeUrl({ clientId: "cid", redirectUri: "https://kicksma.sh/api/google/drive/callback", state: "n0nce", codeChallenge: "ch" }));
    expect(u.origin + u.pathname).toBe("https://accounts.google.com/o/oauth2/v2/auth");
    expect(Object.fromEntries(u.searchParams)).toEqual({
      client_id: "cid",
      redirect_uri: "https://kicksma.sh/api/google/drive/callback",
      response_type: "code",
      scope: DRIVE_SCOPE,
      access_type: "offline",
      prompt: "consent",
      trigger_onepick: "true",
      include_granted_scopes: "false",
      state: "n0nce",
      code_challenge: "ch",
      code_challenge_method: "S256",
    });
    expect(DRIVE_SCOPE).toBe("https://www.googleapis.com/auth/drive.file");
  });

  it("reads the picked file, its link, and the reason a try came back", () => {
    expect(pickedFileOf(new URLSearchParams({ picked_file_ids: `${FILE},other` }))).toBe(FILE);
    expect(pickedFileOf(new URLSearchParams({ picked_file_ids: "../etc" }))).toBeNull();
    expect(pickedFileOf(new URLSearchParams())).toBeNull();
    // The link the match keeps is one the reel host already knows as a Drive file.
    expect(linkSourceOf(driveFileUrl(FILE))).toEqual({ kind: "drive", file: FILE });
    expect(driveWhyOf("denied")).toBe("denied");
    expect(driveWhyOf("nofile")).toBe("nofile");
    expect(driveWhyOf("<script>")).toBeNull();
    expect(driveWhyOf(undefined)).toBeNull();
  });
});

describe("the sealed state", () => {
  it("keeps the match, the nonce, the verifier and 'Make a new reel' for ten minutes, unreadable", () => {
    const s = newDriveState("ABCD", NOW, true);
    expect(checkDriveState(s.cookie, s.nonce, NOW)).toEqual({ ok: true, code: "ABCD", verifier: s.verifier, again: true });
    expect(checkDriveState(newDriveState("ABCD", NOW).cookie, null, NOW)).toEqual({ ok: false, code: "ABCD" });
    expect(checkDriveState(s.cookie, s.nonce, new Date(NOW.getTime() + STATE_TTL_MS))).toEqual({ ok: false, code: "ABCD" });
    expect(checkDriveState(s.cookie, "another", NOW)).toEqual({ ok: false, code: "ABCD" });
    expect(s.cookie).not.toContain(s.verifier);
    expect(s.cookie).not.toContain(s.nonce);
    const [v, iv, body] = s.cookie.split(".");
    const flipped = `${v}.${iv}.${body[0] === "A" ? "B" : "A"}${body.slice(1)}`;
    expect(checkDriveState(flipped, s.nonce, NOW)).toEqual({ ok: false, code: null });
    expect(checkDriveState(undefined, s.nonce, NOW)).toEqual({ ok: false, code: null });
    // The base64url SHA-256 of the verifier, unpadded (RFC 7636, S256); the value was computed apart, with Python's hashlib.
    expect(codeChallenge("dBjftJeZ4CVP-mJ92K9qeyHHsXT8Vm7ptkXvU3jkOZk")).toBe("ICBVVjQ1-o_m714vx0gdqv8hLIHueK6yVFx9EnP9Gx0");
  });
});

describe("the start", () => {
  it("sends a signed-in player to Google with a fresh state, and anyone else back to the match", async () => {
    const { GET } = await import("@/app/api/google/drive/start/route");
    const { ev, ana } = await played("start");
    const out = await GET(withCookie(`https://kicksma.sh/api/google/drive/start?code=${ev.code}`));
    expect(out.headers.get("location")).toBe(`https://kicksma.sh/${ev.code}`);
    session.id = ana.id;
    const res = await GET(withCookie(`https://kicksma.sh/api/google/drive/start?code=${ev.code}&again=1`));
    const to = new URL(res.headers.get("location")!);
    expect(to.host).toBe("accounts.google.com");
    expect(to.searchParams.get("redirect_uri")).toBe("https://kicksma.sh/api/google/drive/callback");
    const set = res.headers.getSetCookie().find((c) => c.startsWith(`${STATE_COOKIE}=`))!;
    expect(set).toMatch(/HttpOnly/i);
    expect(set).toMatch(/Path=\/api\/google/);
    const cookie = decodeURIComponent(set.split(";")[0].slice(STATE_COOKIE.length + 1));
    const state = checkDriveState(cookie, to.searchParams.get("state"), new Date());
    expect(state).toMatchObject({ ok: true, code: ev.code, again: true });
    expect(to.searchParams.get("code_challenge")).toBe(codeChallenge(state.verifier!));
    // No Google keys: the button is not on the page, and the route sends the player back.
    delete process.env.GOOGLE_OAUTH_CLIENT_SECRET;
    const off = await GET(withCookie(`https://kicksma.sh/api/google/drive/start?code=${ev.code}`));
    expect(off.headers.get("location")).toBe(`https://kicksma.sh/${ev.code}`);
  });
});

describe("the callback", () => {
  it("makes the picked file the match's link and hands it to the reel host with the refresh token", async () => {
    const { GET } = await import("@/app/api/google/drive/callback/route");
    const { ev, ana } = await played("callback");
    session.id = ana.id;
    const calls = fakeFetch((url) => (url === "https://oauth2.googleapis.com/token" ? json({ access_token: "ya29.x", expires_in: 3599, refresh_token: "1//0g-refresh", scope: DRIVE_SCOPE }) : json({ ok: true })));
    const s = newDriveState(ev.code, new Date());
    const res = await GET(withCookie(`https://kicksma.sh/api/google/drive/callback?code=4/abc&state=${s.nonce}&picked_file_ids=${FILE}`, s.cookie));
    expect(res.headers.get("location")).toBe(`https://kicksma.sh/${ev.code}`);
    expect(calls.map((c) => c.url)).toEqual(["https://oauth2.googleapis.com/token", expect.stringMatching(new RegExp(`^${HOST}/u/[A-Za-z0-9_-]+/link$`))]);
    expect(Object.fromEntries(new URLSearchParams(String(calls[0].init.body)))).toEqual({ client_id: "test-client.apps.googleusercontent.com", client_secret: "test-secret", code: "4/abc", code_verifier: s.verifier, grant_type: "authorization_code", redirect_uri: "https://kicksma.sh/api/google/drive/callback" });
    expect(JSON.parse(String(calls[1].init.body))).toEqual({ kind: "drive", file: FILE, refresh: "1//0g-refresh" });
    const [row] = await db.select().from(matchReels).where(eq(matchReels.eventId, ev.id));
    expect(row).toMatchObject({ status: "asked", source: "upload", sourceUrl: driveFileUrl(FILE), requestedBy: ana.id });
    // The refresh token is never kept: not in the row, not in a cookie.
    expect(JSON.stringify(row)).not.toContain("1//0g-refresh");
    expect(res.headers.getSetCookie().join(";")).not.toContain("refresh");
  });

  it("sends the player back with the reason when it cannot go on", async () => {
    const { GET } = await import("@/app/api/google/drive/callback/route");
    const { ev, ana } = await played("why");
    session.id = ana.id;
    const at = (q: string, cookie?: string) => GET(withCookie(`https://kicksma.sh/api/google/drive/callback?${q}`, cookie)).then((r) => r.headers.get("location"));
    const s = newDriveState(ev.code, new Date());
    expect(await at(`state=${s.nonce}&code=x`)).toBe("https://kicksma.sh/");
    expect(await at(`state=another&code=x&picked_file_ids=${FILE}`, s.cookie)).toBe(`https://kicksma.sh/${ev.code}?drive=expired`);
    expect(await at(`state=${s.nonce}&error=access_denied`, s.cookie)).toBe(`https://kicksma.sh/${ev.code}?drive=denied`);
    expect(await at(`state=${s.nonce}&code=x`, s.cookie)).toBe(`https://kicksma.sh/${ev.code}?drive=nofile`);
    fakeFetch(() => json({ error: "invalid_grant" }, 400));
    expect(await at(`state=${s.nonce}&code=x&picked_file_ids=${FILE}`, s.cookie)).toBe(`https://kicksma.sh/${ev.code}?drive=failed`);
    // The reel host does not answer: the link fails as a pasted one does, and the page asks again.
    fakeFetch((url) => (url.startsWith("https://oauth2") ? json({ refresh_token: "1//0g-r" }) : new Response("down", { status: 503 })));
    expect(await at(`state=${s.nonce}&code=x&picked_file_ids=${FILE}`, s.cookie)).toBe(`https://kicksma.sh/${ev.code}?drive=failed`);
    const [row] = await db.select().from(matchReels).where(eq(matchReels.eventId, ev.id));
    expect(row.status).not.toBe("asked");
  });
});

describe("the token for the reel host", () => {
  it("gives a fresh access token for the link's ticket, and nothing without one", async () => {
    const { POST } = await import("@/app/api/google/drive/token/route");
    const post = (body: unknown) => POST(new Request("https://kicksma.sh/api/google/drive/token", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) }));
    const calls = fakeFetch(() => json({ access_token: "ya29.fresh", expires_in: 3599 }));
    expect((await post({ ticket: "nope", refresh: "1//0g-r" })).status).toBe(401);
    expect(calls).toHaveLength(0);
    const ticket = await signUploadTicket("tok_drive_test_0123456789abcdef", KEYS, new Date());
    expect((await post({ ticket })).status).toBe(400);
    const ok = await post({ ticket, refresh: "1//0g-r" });
    expect(ok.status).toBe(200);
    expect(await ok.json()).toEqual({ access: "ya29.fresh", expiresIn: 3599 });
    expect(Object.fromEntries(new URLSearchParams(String(calls[0].init.body)))).toEqual({ client_id: "test-client.apps.googleusercontent.com", client_secret: "test-secret", refresh_token: "1//0g-r", grant_type: "refresh_token" });
    fakeFetch(() => json({ error: "invalid_grant" }, 400));
    expect((await post({ ticket, refresh: "1//0g-r" })).status).toBe(502);
  });
});
