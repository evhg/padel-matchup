import { describe, expect, it } from "vitest";
import { execFileSync } from "node:child_process";

// End-to-end Option 2C full-reel & fast-reel orchestrator connecting honest, stats, escalate, rally_rank, and movement.
describe("Option 2C full-reel pipeline orchestrator", () => {
  it("passes the option2c orchestrator checks (scripts/highlights/test_option2c.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_option2c.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });
});
