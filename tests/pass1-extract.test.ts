import { execFileSync } from "node:child_process";
import { describe, expect, it } from "vitest";

describe("zero-API Pass 1 film-artifact extractor", () => {
  it("passes scripts/highlights/test_pass1_extract.py", () => {
    const out = execFileSync("python3", ["-I", "scripts/highlights/test_pass1_extract.py"], { encoding: "utf8" });
    expect(out.trim()).toMatch(/^ok \d+ checks$/);
  });
});
