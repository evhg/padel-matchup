import { describe, expect, it } from "vitest";
import { execFileSync } from "node:child_process";

describe("Option A match-folder runner and 20 TB archive planner", () => {
  it("passes option2c_runner and archive_plan checks (scripts/highlights/test_option2c_runner.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_option2c_runner.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });
});
