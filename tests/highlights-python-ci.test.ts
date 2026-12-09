import { describe, expect, it } from "vitest";
import { execFileSync } from "node:child_process";

// Guard every pure-stdlib Python test suite that was previously unwired, plus syntax-check every
// Python file under scripts/ so broken Modal/Mac pipeline scripts fail CI immediately.
describe("Python highlight pipeline CI guards", () => {
  it("passes the padel point-end rules checks (scripts/highlights/test_point_end.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_point_end.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });

  it("passes the reel wall-clock stamp checks (scripts/highlights/test_stamp.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_stamp.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });

  it("passes the Option A stage 2 escalation checks (scripts/highlights/test_escalate_run.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_escalate_run.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });

  it("passes the reel host download-link checks (scripts/highlights/modal/test_links.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/modal/test_links.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });

  it("passes the reel host serve helper and retry checks (scripts/highlights/modal/test_serve.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/modal/test_serve.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });

  it("compiles every .py file under scripts/ with zero syntax errors", () => {
    const out = execFileSync(
      "python3",
      [
        "-I",
        "-c",
        "import pathlib, py_compile; files = sorted(pathlib.Path('scripts').rglob('*.py')); [py_compile.compile(str(p), doraise=True) for p in files]; print(f'ok {len(files)} files')",
      ],
      { encoding: "utf8" },
    );
    expect(out).toMatch(/^ok \d+ files/);
  });
});
