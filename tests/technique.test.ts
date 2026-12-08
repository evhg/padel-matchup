import { describe, expect, it } from "vitest";
import { execFileSync } from "node:child_process";

// Step 9: deterministic padel video technique analysis (calibration, cropped-foot estimation,
// shot-variant recognition, biomechanics grading, proportion-matched ghost skeleton, and 2-page report).
describe("player video technique analysis engine", () => {
  it("passes the technique biomechanics checks (scripts/highlights/test_technique.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_technique.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });
});
