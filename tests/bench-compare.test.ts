import { describe, expect, it } from "vitest";
import { execFileSync } from "node:child_process";

// Step 33 Part 2 multi-model comparison, hybrid/consensus Option 2C evaluator, and Modal runner fixes.
describe("Step 33 multi-model benchmark comparator", () => {
  it("passes the bench_compare checks (scripts/highlights/test_bench_compare.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_bench_compare.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });
});
