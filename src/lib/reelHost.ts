import "server-only";
import { signUploadTicket, type LinkSource } from "@/lib/domain/matchReel";

/**
 * The reel host takes the link's file (`POST /u/<token>/link` in serve.py); false when it did not answer yes. A Drive file
 * keeps the `file` field, the shape a reel host from before 2 December 2026 reads.
 */
export async function askHostToFetch(host: string, link: { token: string; source: LinkSource }, keys: { priv: string; pub: string }): Promise<boolean> {
  try {
    const ticket = await signUploadTicket(link.token, keys, new Date());
    const res = await fetch(`${host}/u/${link.token}/link`, {
      method: "POST",
      headers: { authorization: `Bearer ${ticket}`, "content-type": "application/json" },
      body: JSON.stringify(link.source),
      signal: AbortSignal.timeout(20_000),
    });
    return res.ok;
  } catch {
    return false;
  }
}
