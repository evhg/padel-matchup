import { describe, expect, it } from "vitest";
import { execFileSync } from "node:child_process";

// The score engine decodes each set from typed set scores, serve sides, end-swap locks (END_SWAP), and
// four-player serve rotation (SERVE_ROT), and stats.py derives match statistics from its output.
describe("the score engine and match stats", () => {
  it("passes the score engine checks (scripts/highlights/test_score_engine.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_score_engine.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });

  it("passes the match stats checks (scripts/highlights/test_stats.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_stats.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });

  it("passes the Step 33 point-end benchmark checks (scripts/highlights/test_bench_pointend.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_bench_pointend.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });

  it("passes the Option 2C selective escalation and camera-call checks (scripts/highlights/test_escalate.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_escalate.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });

  it("passes the spoken score-call and unfinished-set checks (scripts/highlights/test_score_calls.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_score_calls.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });
});
