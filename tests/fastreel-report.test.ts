import { describe, expect, it } from "vitest";
import { execFileSync } from "node:child_process";

describe("Modal fastreel report retry and helper checks", () => {
  it("passes the fastreel pure helper and Report.post retry checks (scripts/highlights/modal/test_fastreel.py)", { timeout: 120_000 }, () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/modal/test_fastreel.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/m);
  });
});
