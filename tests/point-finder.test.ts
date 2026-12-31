import { execFileSync } from "node:child_process";
import { existsSync, writeSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

// The point finder of the fast reel (scripts/highlights/point_finder.py) and the serve readers that it uses (score_readers.py).
// The rules of the point finder (warm-up, breaks, the reel list, when a film is refused) and the serve readers use the standard library only, so they run
// on every machine. The rest needs numpy, scipy and OpenCV. The gate on the Mac has them in a venv, so there every check must run; a plain python3 (CI) has not.
const python = (py: string, script: string) =>
  execFileSync(py, ["-I", script], { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] }).trim().split("\n").pop() ?? "";

/** The Python for the tests that need numpy, as in highlights-python-ci.test.ts: HL_PYTHON (CI sets it), else the venv of the Mac, else python3. */
function pythonWithNumpy(): string {
  const venv = join(homedir(), "kicksmash/venv/bin/python");
  return process.env.HL_PYTHON || (existsSync(venv) ? venv : "python3");
}

function hasPackages(): boolean {
  try {
    execFileSync("python3", ["-I", "-c", "import numpy, scipy, cv2"], { stdio: "ignore" });
    return true;
  } catch {
    return false;
  }
}

/** Where a Python with numpy is named or found, or python3 has the packages, every check must run. Else the suite says "ok 0 checks, WITHOUT numpy", and so does the line here. */
function wholeOrNone(script: string): void {
  const py = pythonWithNumpy();
  const last = python(py, script);
  writeSync(1, `${script.split("/").pop()}: ${last}\n`); // not console.log: vitest hides that for a test that passes when an agent runs it
  expect(last).toMatch(py === "python3" && !hasPackages() ? /^ok \d+ checks/ : /^ok [1-9]\d* checks$/);
}

describe("point finder", () => {
  it("passes the checks of its rules (scripts/highlights/test_point_finder_rules.py)", () => {
    expect(python("python3", "scripts/highlights/test_point_finder_rules.py")).toMatch(/^ok [1-9]\d* checks$/);
  });

  it("passes the checks of the true start and end of a rally (scripts/highlights/test_rally_times.py)", { timeout: 60_000 }, () => {
    expect(python("python3", "scripts/highlights/test_rally_times.py")).toMatch(/^ok [1-9]\d* checks$/);
  });

  it("passes the checks of the serve readers (scripts/highlights/test_score_readers.py)", () => {
    expect(python("python3", "scripts/highlights/test_score_readers.py")).toMatch(/^ok [1-9]\d* checks$/);
  });

  it("passes the checks of the ball in a pause (scripts/highlights/test_ball_joins.py)", () => {
    // The rules of play need the standard library only. The cut of a film needs numpy, OpenCV and ffmpeg: python3 without them says so in its line.
    const py = pythonWithNumpy();
    const plain = python("python3", "scripts/highlights/test_ball_joins.py");
    expect(plain).toMatch(py === "python3" && hasPackages() ? /^ok [1-9]\d* checks$/ : /^ok [1-9]\d* checks(, WITHOUT (numpy|ffmpeg))?$/);
    if (py === "python3") {
      writeSync(1, `test_ball_joins.py: ${plain}\n`);
      return;
    }
    const last = python(py, "scripts/highlights/test_ball_joins.py");
    writeSync(1, `test_ball_joins.py: ${last}\n`);
    expect(last).toMatch(/^ok [1-9]\d* checks$/);
  });

  it("passes the checks that need numpy, scipy and OpenCV (scripts/highlights/test_point_finder.py)", { timeout: 180_000 }, () => {
    wholeOrNone("scripts/highlights/test_point_finder.py");
  });

  // The ffmpeg calls whose pictures a program measures (court, bodies, faces) have a fixed number of filter threads. Without numpy it checks the runner's rule and the source, and says so.
  it("passes the checks of the measured pictures (scripts/highlights/test_measured.py)", { timeout: 120_000 }, () => {
    wholeOrNone("scripts/highlights/test_measured.py");
  });
});
