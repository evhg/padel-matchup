import "server-only";
import { createCipheriv, createDecipheriv, createHash, createHmac, randomBytes, timingSafeEqual } from "node:crypto";
import { isValidShareCode } from "@/lib/codes";
import { sessionSecret } from "@/lib/env";

/**
 * The state of "Choose from Google Drive" (src/lib/domain/googleDrive.ts): nothing in the database. One cookie,
 * `km_gdrive_state`, on /api/google only, for ten minutes: the match it started from, a nonce Google sends back as
 * `state`, the PKCE verifier and the end, sealed with AES-256-GCM under a key derived from the session secret for this
 * purpose alone (as `src/lib/tiktok/seal.ts` does for TikTok). No Google token is ever kept in a cookie: the callback
 * hands the refresh token to the reel host for the one download, and the reel host deletes it when the film is in.
 */
export const STATE_COOKIE = "km_gdrive_state";
export const STATE_PATH = "/api/google";
export const STATE_TTL_MS = 10 * 60_000;

const key = () => createHmac("sha256", sessionSecret()).update("gdrive:state:v1").digest();

/** The cookie's options. Secure outside development, as the session cookie is. */
export const cookieOptions = (maxAgeSec: number) => ({ httpOnly: true, sameSite: "lax" as const, secure: process.env.NODE_ENV === "production", path: STATE_PATH, maxAge: Math.max(0, Math.floor(maxAgeSec)) });

function same(a: string, b: string): boolean {
  const x = Buffer.from(a);
  const y = Buffer.from(b);
  return x.length === y.length && timingSafeEqual(x, y);
}

function seal(value: unknown): string {
  const iv = randomBytes(12);
  const c = createCipheriv("aes-256-gcm", key(), iv);
  const body = Buffer.concat([c.update(JSON.stringify(value), "utf8"), c.final(), c.getAuthTag()]);
  return `g1.${iv.toString("base64url")}.${body.toString("base64url")}`;
}

function unseal(value: string | null | undefined): Record<string, unknown> | null {
  if (typeof value !== "string" || value.length > 600) return null;
  const [v, ivRaw, bodyRaw, more] = value.split(".");
  if (v !== "g1" || !ivRaw || !bodyRaw || more !== undefined) return null;
  try {
    const iv = Buffer.from(ivRaw, "base64url");
    const body = Buffer.from(bodyRaw, "base64url");
    if (iv.length !== 12 || body.length < 17) return null;
    const d = createDecipheriv("aes-256-gcm", key(), iv);
    d.setAuthTag(body.subarray(body.length - 16));
    const json = JSON.parse(Buffer.concat([d.update(body.subarray(0, body.length - 16)), d.final()]).toString("utf8")) as unknown;
    return json && typeof json === "object" ? (json as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

/** The code challenge of a verifier: the base64url SHA-256 of RFC 7636 (Google's; TikTok's is hex). */
export const codeChallenge = (verifier: string) => createHash("sha256").update(verifier, "ascii").digest("base64url");

const VERIFIER = /^[A-Za-z0-9_-]{43,128}$/;

/** A fresh state: the nonce for Google's `state`, a verifier, and the sealed cookie that keeps them with the match (and "Make a new reel"). */
export function newDriveState(code: string, now: Date, again = false): { nonce: string; verifier: string; cookie: string } {
  const nonce = randomBytes(18).toString("base64url");
  const verifier = randomBytes(48).toString("base64url");
  return { nonce, verifier, cookie: seal({ c: code, n: nonce, v: verifier, e: now.getTime() + STATE_TTL_MS, a: again }) };
}

/**
 * The match a callback belongs to, and its verifier. `code` is null when the cookie is not ours at all; `ok` is true
 * only when this server sealed it, it has not run out, and Google sent back its nonce.
 */
export function checkDriveState(cookie: string | null | undefined, returned: string | null, now: Date): { ok: boolean; code: string | null; verifier?: string; again?: boolean } {
  const json = unseal(cookie);
  const code = typeof json?.c === "string" && isValidShareCode(json.c) ? json.c : null;
  if (!json || !code || typeof json.n !== "string" || typeof json.v !== "string" || !VERIFIER.test(json.v) || typeof json.e !== "number") return { ok: false, code: null };
  if (json.e <= now.getTime()) return { ok: false, code };
  if (typeof returned !== "string" || !same(returned, json.n)) return { ok: false, code };
  return { ok: true, code, verifier: json.v, again: json.a === true };
}
