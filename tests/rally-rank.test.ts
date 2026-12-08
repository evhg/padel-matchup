import { describe, expect, it } from "vitest";
import { execFileSync } from "node:child_process";

// Automated fast-reel rally ranker & 'one clip, one point' guard (v8 standard).
describe("automated fast-reel rally ranker", () => {
  it("passes the rally_rank checks (scripts/highlights/test_rally_rank.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_rally_rank.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });
});
