import { afterAll, beforeAll, describe, expect, it } from "vitest";
import { execFileSync } from "node:child_process";
import { eq } from "drizzle-orm";
import type { Db } from "@/db";
import { events } from "@/db/schema";
import { createEvent } from "@/lib/domain/events";
import { checkStat, MAX_MARGIN } from "@/lib/domain/matchStatKinds";
import { matchNumbers, recordMatchStats } from "@/lib/domain/matchStats";
import { createPlayer } from "@/lib/domain/players";
import { joinEvent } from "@/lib/domain/slots";
import { createTestDb, HOUR } from "./helpers/db";

// Steps 3, 7 & 8: court homography, smoothed movement & tactical zones, near-side shot speed, and honest stat cards.
describe("court homography, player movement stats, and reel stat cards", () => {
  let db: Db;
  let close: () => Promise<void>;
  beforeAll(async () => ({ db, close } = await createTestDb()));
  afterAll(() => close());

  it("passes the movement and stat-card checks (scripts/highlights/test_movement.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_movement.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });

  it("emits /api/admin/match-stats rows that pass checkStat() and persist cleanly via recordMatchStats()", async () => {
    const py = [
      "import json, sys",
      "sys.path.insert(0, 'scripts/highlights')",
      "import movement as mv",
      "res = mv.build_match_stats_payload(",
      "  engine_stats={'ok': True, 'in_a_row': {'pair': 0, 'games': 4}, 'breaks': {'by': [3, 1]}, 'on_serve': {'by_server': {'Ana': (8, 10), 'Bo': (6, 10)}}},",
      "  longest_rally={'pair': 1, 'duration_s': 28.4, 'margin': 0.03},",
      "  player_distances={'Ana': {'distance_m': 1420.5, 'margin': 0.05}, 'Cy': {'distance_m': 980.0, 'margin': 0.14}},",
      "  fastest_shots={'Bo': {'ok': True, 'kmh': 112.4, 'margin': 0.07}, 'Di': {'ok': False, 'kmh': 95.0, 'margin': 0.18, 'why': 'margin_above_10pct'}},",
      "  pair_players={0: ('Ana', 'Bo'), 1: ('Cy', 'Di')},",
      ")",
      "print(json.dumps(res))",
    ].join("\n");
    const payload = JSON.parse(execFileSync("python3", ["-I", "-c", py], { encoding: "utf8" })) as {
      stats: Array<{ kind: string; player: string; partner?: string; value: number; margin?: number }>;
      dropped: Array<{ kind: string; player?: string; why: string }>;
    };

    expect(payload.stats.length).toBeGreaterThanOrEqual(6);
    expect(payload.dropped.map((d) => d.kind)).toEqual(["distance", "fastestShot"]);

    for (const row of payload.stats) {
      const verdict = checkStat({ kind: row.kind, value: row.value, margin: row.margin, partner: row.partner });
      expect(verdict.ok, `movement.py row rejected by matchStatKinds.ts: ${JSON.stringify(row)} -> ${JSON.stringify(verdict)}`).toBe(true);
      if (row.margin != null) expect(row.margin).toBeLessThanOrEqual(MAX_MARGIN);
    }

    // End-to-end DB contract: persist the exact Python payload into a played match and read it back.
    const now = new Date();
    const ana = await createPlayer(db, { displayName: "Ana", locale: "en" });
    const bo = await createPlayer(db, { displayName: "Bo", locale: "en" });
    const cy = await createPlayer(db, { displayName: "Cy", locale: "en" });
    const di = await createPlayer(db, { displayName: "Di", locale: "en" });
    const ev = await createEvent(db, {
      creatorPlayerId: ana.id,
      type: "match",
      startsAt: new Date(now.getTime() + 2 * HOUR),
      tz: "Asia/Bangkok",
      venueName: "Parity Padel Club",
      whenFull: "waitlist",
    });
    for (const p of [ana, bo, cy, di]) {
      await joinEvent(db, { eventId: ev.id, playerId: p.id }).catch(() => undefined);
    }
    await db.update(events).set({ startsAt: new Date(now.getTime() - 2 * HOUR), status: "past" }).where(eq(events.id, ev.id));

    const write = await recordMatchStats(db, { code: ev.code, stats: payload.stats, now });
    expect(write.refused).toEqual([]);
    expect(write.saved).toBeGreaterThanOrEqual(10); // pair stats store 2 rows (one per partner)

    const shown = await matchNumbers(db, ev.id);
    const kinds = new Set(shown.map((s) => s.kind));
    expect(kinds.has("gamesInRow")).toBe(true);
    expect(kinds.has("breaks")).toBe(true);
    expect(kinds.has("servePointsWon")).toBe(true);
    expect(kinds.has("longestRally")).toBe(true);
    expect(kinds.has("distance")).toBe(true);
    expect(kinds.has("fastestShot")).toBe(true);
  });
});
