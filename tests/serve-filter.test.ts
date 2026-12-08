import { describe, expect, it } from "vitest";
import { execFileSync } from "node:child_process";

// Step 1 serve spotter Stage-2 candidate filter, warm-up/break removal, 3-player edge-safe formation scoring, and 60 fps contact snap.
describe("Step 1 serve candidate filter and contact snapper", () => {
  it("passes the serve_filter checks (scripts/highlights/test_serve_filter.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_serve_filter.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });
});
