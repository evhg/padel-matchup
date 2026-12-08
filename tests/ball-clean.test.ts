import { describe, expect, it } from "vitest";
import { execFileSync } from "node:child_process";

// Far-end ball detector helpers: static net-band suppression and glass-foot bounce recovery.
describe("far-end ball detector cleaning and glass-foot bounce recovery", () => {
  it("passes the ball_clean checks (scripts/highlights/test_ball_clean.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_ball_clean.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });
});
