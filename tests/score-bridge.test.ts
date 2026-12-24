import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

describe("running-score bridge and scorebox film-time alignment", () => {
  it("passes scripts/highlights/test_stamp.py (including film_time/clip_time/match_score_row)", () => {
    const out = execFileSync("python3", ["-I", "scripts/highlights/test_stamp.py"], { encoding: "utf8" });
    expect(out.trim()).toMatch(/^ok \d+ checks$/);
  });

  it("passes scripts/highlights/test_score_bridge.py", () => {
    const out = execFileSync("python3", ["-I", "scripts/highlights/test_score_bridge.py"], { encoding: "utf8" });
    expect(out.trim()).toMatch(/^ok \d+ checks$/);
  }, 180_000); // 15,000 checks: 18 s on a free machine, 39 s on GitHub's

  it("wires scorebox.py through stamp.match_score_row for whole-film timestamps", () => {
    const src = readFileSync("scripts/highlights/scorebox.py", "utf8");
    expect(src).toContain("stamp.match_score_row(SC['points'], c['serve_t'], clip_idx, STR, FILM)");
  });

  it("wires modal/fastreel.py through score_bridge.refine_fastreel_points for v8 rally/slowmo guards", () => {
    const src = readFileSync("scripts/highlights/modal/fastreel.py", "utf8");
    expect(src).toContain("score_bridge.refine_fastreel_points(");
  });
});
