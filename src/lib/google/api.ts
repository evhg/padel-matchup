import "server-only";
import { baseUrl, googleDriveKeys } from "@/lib/config";

/**
 * Google's token endpoint, the two calls "Choose from Google Drive" makes (src/lib/domain/googleDrive.ts): the code for a
 * refresh token after the sign-in, and a refresh token for a fresh access token when the reel host asks. The client
 * secret stays here, on the server; nothing else of Google's is called.
 */
const TOKEN_URL = "https://oauth2.googleapis.com/token";
type Fetch = typeof fetch;

export const driveRedirectUri = () => `${baseUrl()}/api/google/drive/callback`;

async function token(body: Record<string, string>, fetchImpl: Fetch): Promise<Record<string, unknown> | null> {
  try {
    const r = await fetchImpl(TOKEN_URL, { method: "POST", headers: { "content-type": "application/x-www-form-urlencoded" }, body: new URLSearchParams(body).toString(), signal: AbortSignal.timeout(15_000) });
    if (!r.ok) return null;
    const json = (await r.json()) as unknown;
    return json && typeof json === "object" ? (json as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

/** The sign-in's code for its tokens (PKCE): the refresh token, or null when Google refused or gave none. */
export async function exchangeDriveCode(code: string, verifier: string, fetchImpl: Fetch = fetch): Promise<{ refresh: string } | null> {
  const keys = googleDriveKeys();
  if (!keys) return null;
  const json = await token({ client_id: keys.clientId, client_secret: keys.clientSecret, code, code_verifier: verifier, grant_type: "authorization_code", redirect_uri: driveRedirectUri() }, fetchImpl);
  const refresh = typeof json?.refresh_token === "string" ? json.refresh_token : null;
  return refresh && refresh.length <= 2000 ? { refresh } : null;
}

/** A fresh access token for a refresh token, with its seconds, or null. */
export async function refreshDriveToken(refresh: string, fetchImpl: Fetch = fetch): Promise<{ access: string; expiresIn: number } | null> {
  const keys = googleDriveKeys();
  if (!keys || refresh.length > 2000) return null;
  const json = await token({ client_id: keys.clientId, client_secret: keys.clientSecret, refresh_token: refresh, grant_type: "refresh_token" }, fetchImpl);
  const access = typeof json?.access_token === "string" ? json.access_token : null;
  const expiresIn = typeof json?.expires_in === "number" ? json.expires_in : 3600;
  return access ? { access, expiresIn } : null;
}
