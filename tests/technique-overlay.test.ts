import { describe, expect, it } from "vitest";
import { execFileSync } from "node:child_process";

// Step 9 overlay layout, automatic multi-rep segmentation, wrist strobe trail, chart recorder, and Modal formcheck syntax.
describe("Step 9 technique video overlay and Modal formcheck worker", () => {
  it("passes the technique overlay checks (scripts/highlights/test_technique_overlay.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_technique_overlay.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });
});
