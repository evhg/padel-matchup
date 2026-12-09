import { describe, expect, it } from "vitest";
import { execFileSync } from "node:child_process";

// Roadmap item 6: reproducible analyzers for Roteo vs Anthropic uptime probe, rate-limit curve, and billing logs.
describe("Roteo vs Anthropic benchmark report analyzers", () => {
  it("passes the bench report checks (scripts/bench/test_bench_reports.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/bench/test_bench_reports.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });

  it("passes the streaming TTFT and prompt-cache loop checks (scripts/bench/test_stream_ttft.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/bench/test_stream_ttft.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });
});
