import { describe, expect, it } from "vitest";
import { execFileSync } from "node:child_process";

// Portrait occlusion checks: welded/chain-link cage mesh, glass reflection over the face/mouth,
// profile-photo fallback when no film frame is clean, and portrait.py syntax verification.
describe("opening portrait quality checks", () => {
  it("passes the portrait mesh, reflection, and fallback checks (scripts/highlights/test_portrait.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_portrait.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });
});
