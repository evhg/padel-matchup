import { describe, expect, it } from "vitest";
import { execFileSync } from "node:child_process";

describe("Gemini 4K point-end reader adapter", () => {
  it("passes the gemini_point_reader checks (scripts/highlights/test_gemini_point_reader.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_gemini_point_reader.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });
});
