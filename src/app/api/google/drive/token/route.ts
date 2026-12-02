import { NextResponse } from "next/server";
import { passportKeys } from "@/lib/config";
import { readUploadTicket } from "@/lib/domain/matchReel";
import { refreshDriveToken } from "@/lib/google/api";

export const dynamic = "force-dynamic";

/**
 * The reel host asks for a fresh Google access token while it downloads a film picked with "Choose from Google Drive"
 * (`fetch_link` in serve.py; an access token lives an hour, and a match's film can take longer):
 *
 *   POST /api/google/drive/token   { "ticket": "<the link's upload ticket>", "refresh": "<the refresh token>" }
 *
 * The ticket is the proof, as for `/api/reel/fetch`, checked before Google is asked anything. The client secret stays
 * here; the answer is `{ "access": "...", "expiresIn": 3599 }`.
 */
export async function POST(req: Request) {
  const body = (await req.json().catch(() => null)) as { ticket?: unknown; refresh?: unknown } | null;
  const keys = passportKeys();
  const token = keys ? await readUploadTicket(body?.ticket, keys.pub, new Date()) : null;
  if (!token) return NextResponse.json({ error: "unauthorized" }, { status: 401 });
  if (typeof body?.refresh !== "string" || !body.refresh) return NextResponse.json({ error: "invalid" }, { status: 400 });
  const got = await refreshDriveToken(body.refresh);
  if (!got) return NextResponse.json({ error: "refused" }, { status: 502 });
  return NextResponse.json(got, { headers: { "cache-control": "no-store" } });
}
