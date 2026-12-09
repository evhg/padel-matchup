import { describe, expect, it } from "vitest";
import { execFileSync } from "node:child_process";

describe("Roteo vs Anthropic body-size limits and agent replay helpers", () => {
  it("passes the size_and_replay checks (scripts/bench/test_size_and_replay.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/bench/test_size_and_replay.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });
});
