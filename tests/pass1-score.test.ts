import { execFileSync } from "node:child_process";
import { describe, expect, it } from "vitest";

describe("zero-API Pass 1 deterministic score builder", () => {
  it("passes scripts/highlights/test_pass1_score.py", () => {
    const out = execFileSync("python3", ["-I", "scripts/highlights/test_pass1_score.py"], { encoding: "utf8" });
    expect(out.trim()).toMatch(/ok \d+ checks$/);
  });
});
