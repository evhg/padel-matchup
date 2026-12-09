import { execFileSync } from "node:child_process";
import { describe, expect, it } from "vitest";

describe("end-to-end two-wave running-score pipeline", () => {
  it("passes scripts/highlights/test_score_pipeline.py", () => {
    const out = execFileSync("python3", ["-I", "scripts/highlights/test_score_pipeline.py"], { encoding: "utf8" });
    expect(out.trim()).toMatch(/^ok \d+ checks$/);
  });

  it("passes scripts/highlights/modal/test_option2c_job.py", () => {
    const out = execFileSync("python3", ["-I", "scripts/highlights/modal/test_option2c_job.py"], { encoding: "utf8" });
    expect(out.trim()).toMatch(/^ok \d+ checks$/);
  });
});
