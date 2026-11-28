import { describe, expect, it } from "vitest";
import { execFileSync } from "node:child_process";

// The full reel's clips open on the serve that a model reads from the picture (scripts/highlights/serve_reader.py, the
// owner's choice of 28 November 2026). Its rule for moving a clip's opening is pure and tested in Python.
describe("the serve reader's rule for a clip's opening", () => {
  it("passes the job's own checks (scripts/highlights/test_serve_reader.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_serve_reader.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });
});
