import { describe, expect, it } from "vitest";
import { execFileSync } from "node:child_process";

// The card "last sure score on film": the reel of a match with no typed result, when the film stops before the match ends.
describe("the card with the last sure score on film", () => {
  it("passes its own checks (scripts/highlights/test_last_score.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_last_score.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });
});
