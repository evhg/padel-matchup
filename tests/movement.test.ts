import { describe, expect, it } from "vitest";
import { execFileSync } from "node:child_process";

// Steps 3, 7 & 8: court homography, smoothed movement & tactical zones, near-side shot speed, and honest stat cards.
describe("court homography, player movement stats, and reel stat cards", () => {
  it("passes the movement and stat-card checks (scripts/highlights/test_movement.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_movement.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });
});
