import { describe, expect, it } from "vitest";
import { execFileSync, spawnSync } from "node:child_process";
import { existsSync, writeSync } from "node:fs";
import { homedir } from "node:os";
import { join } from "node:path";

/** The Python for the tests that need numpy: HL_PYTHON (CI sets it), else the venv of the Mac, else python3. */
function pythonWithNumpy(): string {
  const venv = join(homedir(), "kicksmash/venv/bin/python");
  return process.env.HL_PYTHON || (existsSync(venv) ? venv : "python3");
}

/** Runs a suite whose larger part needs numpy (and an ffmpeg with zscale). Where a Python with numpy is named or found (the gate on the Mac), every check
 *  must run: a count of 1 or more, and nothing behind it. Without one (CI) the short count passes, and the printed line says how many checks did not run. */
function wholeOrShort(script: string): void {
  const py = pythonWithNumpy();
  const full = "/opt/homebrew/opt/ffmpeg-full/bin"; // the ffmpeg of the Mac that has zscale
  const env = { ...process.env, PATH: existsSync(full) ? `${full}:${process.env.PATH}` : process.env.PATH };
  const out = execFileSync(py, ["-I", script], { encoding: "utf8", env });
  const last = out.trim().split("\n").pop() ?? ""; // the lines before it are what the code under test printed
  writeSync(1, `${script.split("/").pop()}: ${last}\n`);
  expect(last).toMatch(py === "python3" ? /^ok \d+ checks/ : /^ok [1-9]\d* checks$/);
}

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

  it("passes the local Mac finish runner checks (scripts/highlights/test_local_finish.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_local_finish.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });

  it("passes the portrait and highlight static checks (scripts/highlights/test_portrait_film.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_portrait_film.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });

  it("passes the automated v8f reel QA gate checks (scripts/highlights/test_reel_qa.py)", () => {
    // Half of these checks (the tall window) need numpy. A Python without it passes and leaves them out, and says so in its line.
    // Where a Python with numpy is named or found (HL_PYTHON, or the venv of the Mac: the gate), all checks must run: the short line.
    // CI has no such Python until its workflow installs numpy and sets HL_PYTHON; there the half without numpy runs, and the gate holds the rest.
    const py = pythonWithNumpy();
    const out = execFileSync(py, ["-I", "scripts/highlights/test_reel_qa.py"], { encoding: "utf8" });
    writeSync(1, `test_reel_qa.py: ${out.trim()}\n`); // not console.log: vitest hides that for a test that passes when an agent runs it
    expect(out).toMatch(py === "python3" ? /^ok \d+ checks/ : /^ok \d+ checks\n$/);
  });

  it("passes the rules of the look of the automatic reel (scripts/highlights/test_look_plan.py)", { timeout: 60_000 }, () => {
    // It needs numpy, scipy, opencv, pillow and soundfile. As above: a Python without them leaves the checks out and says so in its line,
    // and where a Python is named or found, all of them must run.
    const py = pythonWithNumpy();
    const out = execFileSync(py, ["-I", "scripts/highlights/test_look_plan.py"], { encoding: "utf8" });
    const line = out.trim().split("\n").pop() ?? "";
    writeSync(1, `test_look_plan.py: ${line}\n`);
    expect(line).toMatch(py === "python3" ? /^ok \d+ checks/ : /^ok [1-9]\d* checks$/);
  });

  it("passes the checks of the opening with the players (scripts/highlights/test_opening.py)", { timeout: 600_000 }, () => {
    // As above. Where a Python is named or found and ffmpeg is there, all of them must run.
    const py = pythonWithNumpy();
    const out = execFileSync(py, ["-I", "scripts/highlights/test_opening.py"], { encoding: "utf8" });
    const line = out.trim().split("\n").pop() ?? "";
    writeSync(1, `test_opening.py: ${line}\n`);
    expect(line).toMatch(/^ok \d+ checks/);
    if (py !== "python3") expect(line).not.toMatch(/^ok 0 /);
  });

  it("passes the v8f exposure, ending, and winning-replay checks (scripts/highlights/test_exposure.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_exposure.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });

  it("passes the v8f 4K 60fps ball tracker checks (scripts/highlights/test_ball_4k.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_ball_4k.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });

  it("passes the 2-view 4K TrackNet neural ball tracker checks (scripts/highlights/test_ball_tracknet.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_ball_tracknet.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });

  it("passes the v9 3D ball physics solver checks (scripts/highlights/test_ball_3d.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_ball_3d.py"], { encoding: "utf8" })).toMatch(/^ok \d+ checks/);
  });

  // With numpy and an ffmpeg that has zscale it makes real cuts of a small drawn film (about 45 s, more on a busy machine); without them it runs its first part.
  it("passes the checks of the cut of the clips (scripts/highlights/test_film_clips.py)", { timeout: 300_000 }, () => {
    wholeOrShort("scripts/highlights/test_film_clips.py");
  });

  // With numpy, opencv and an ffmpeg that has zscale it colours small drawn films (about a minute); without them it says so and checks what it can.
  it("passes the checks of the colours of a clip (scripts/highlights/test_reel_colour.py)", { timeout: 300_000 }, () => {
    wholeOrShort("scripts/highlights/test_reel_colour.py");
  });

  // With numpy, opencv and ffmpeg it also draws eleven short parts from made-up films (about 40 s); without them it says so and checks what it can.
  it("passes the checks of the name tags (scripts/highlights/test_name_tags.py)", { timeout: 300_000 }, () => {
    wholeOrShort("scripts/highlights/test_name_tags.py");
  });

  // It needs numpy: a Python without it cannot run it, so there it is left out, and the line says so.
  it("passes the checks of the points of a fast reel (scripts/highlights/test_fast_points.py)", { timeout: 60_000 }, () => {
    const py = pythonWithNumpy();
    if (py === "python3" && spawnSync(py, ["-I", "-c", "import numpy, scipy"]).status !== 0) {
      writeSync(1, "test_fast_points.py: left out, python3 has no numpy or no scipy\n");
      return;
    }
    const line = execFileSync(py, ["-I", "scripts/highlights/test_fast_points.py"], { encoding: "utf8" }).trim().split("\n").pop() ?? "";
    writeSync(1, `test_fast_points.py: ${line}\n`);
    expect(line).toMatch(/^ok [1-9]\d* checks$/);
  });

  it("passes the checks of the door to the private score module (scripts/highlights/test_score_door.py)", { timeout: 120_000 }, () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_score_door.py"], { encoding: "utf8" })).toMatch(/^ok [1-9]\d* checks/m);
  });

  it("passes the checks of the last shot of a rally (scripts/highlights/test_last_shot.py)", () => {
    expect(execFileSync("python3", ["-I", "scripts/highlights/test_last_shot.py"], { encoding: "utf8" })).toMatch(/^ok [1-9]\d* checks$/m);
  });

  // It needs numpy, scipy, opencv, pillow and ffmpeg, and draws small parts (one to three minutes). Without them it leaves everything out and says so in its line.
  // A clone that does not have the commit with which it compares a replay with a name says that too: every other check has run then.
  it("passes the checks of the replays on the ball (scripts/highlights/test_ball_replay.py)", { timeout: 600_000 }, () => {
    const py = pythonWithNumpy();
    const full = "/opt/homebrew/opt/ffmpeg-full/bin";
    const env = { ...process.env, PATH: existsSync(full) ? `${full}:${process.env.PATH}` : process.env.PATH };
    const line = execFileSync(py, ["-I", "scripts/highlights/test_ball_replay.py"], { encoding: "utf8", env }).trim().split("\n").pop() ?? "";
    writeSync(1, `test_ball_replay.py: ${line}\n`);
    expect(line).toMatch(py === "python3" ? /^ok \d+ checks/ : /^ok [1-9]\d* checks(, WITHOUT commit 3e7b14c0: .*)?$/);
  });

  // The same needs: drawn films of 60, 30, and 30, 50 and 58 in a container of 60, through the cut, the plan and the drawing of a slow replay (about a minute).
  it("passes the checks of slow replays of films of several rates (scripts/highlights/test_slow_rates.py)", { timeout: 600_000 }, () => {
    wholeOrShort("scripts/highlights/test_slow_rates.py");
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

  it("classifies highlight-only vs full PR scopes pessimistically in scripts/ci-scope.mjs", () => {
    const hi = execFileSync(
      "node",
      ["scripts/ci-scope.mjs", "--files", "scripts/highlights/escalate.py", "tests/score-pipeline.test.ts", "ROADMAP.md"],
      { encoding: "utf8" },
    ).trim();
    expect(hi).toBe("highlights");

    for (const fullPath of [
      "src/lib/domain/matchReel.ts",
      "drizzle/0001_init.sql",
      ".github/workflows/ci.yml",
      "package.json",
      "tests/match-reel.test.ts",
    ]) {
      const got = execFileSync(
        "node",
        ["scripts/ci-scope.mjs", "--files", "scripts/highlights/escalate.py", fullPath],
        { encoding: "utf8" },
      ).trim();
      expect(got).toBe("full");
    }

    expect(execFileSync("node", ["scripts/ci-scope.mjs", "--files"], { encoding: "utf8" }).trim()).toBe("full");
    const list = execFileSync("node", ["scripts/ci-scope.mjs", "--highlight-tests"], { encoding: "utf8" }).trim();
    expect(list).toContain("tests/highlights-python-ci.test.ts");
    expect(list).toContain("tests/portrait.test.ts"); // the proof rule of the portraits without names: plain Python
    expect(list).toContain("tests/rules.test.ts");
  });
});

// THROWAWAY BRANCH, NOT FOR MAIN: one part of the free rehearsal of the reel job in the base system of the cloud images.
describe("rehearsal on the image base system", () => {
  it("ends with REHEARSAL OK", () => {
    const r = spawnSync("docker", ["run", "--rm", "-v", process.cwd() + ":/repo", "-w", "/repo", "-e", "REHEARSE_DIR=/tmp/reel-rehearsal", "-e", "REHEARSE_IMAGES=0", "-e", "REHEARSE_FILM=0", "-e", "REHEARSE_CORES=4", "-e", "REHEARSE_TEST_ONLY=test_court_find.py:HiddenFarLine.test_the_band_is_not_the_line test_court_find.py:HiddenFarLine.test_the_first_look_does_not_pass_on_the_band test_court_find.py:HiddenFarLine.test_no_fit_of_the_second_look_sees_the_band test_court_find.py:HiddenFarLine.test_the_track_does_not_follow_the_band test_court_find.py:HiddenFarLine.test_a_line_beside_the_band_is_refused test_court_find.py:HiddenFarLine.test_the_limit_of_the_open_line test_court_find.py:HiddenFarLine.test_what_a_line_beside_the_band_is test_court_find.py:HiddenFarLine.test_a_picture_that_cannot_say_it test_court_find.py:HiddenFarLine.test_a_strip_too_narrow_for_its_blur test_court_find.py:HiddenFarLine.test_a_floor_that_gets_lighter_is_no_line test_court_find.py:HiddenFarLine.test_every_place_of_the_line_is_measured_or_hidden test_court_find.py:HiddenFarLine.test_a_wide_film_that_passes_stays_as_it_was test_court_find.py:HiddenFarLine.test_a_wide_film_stays_as_it_was_only_there test_court_find.py:HiddenFarLine.test_a_line_in_the_open_must_be_found test_court_find.py:HiddenFarLine.test_a_line_that_is_hidden_in_part test_court_find.py:HiddenFarLine.test_no_error_is_stated_where_nobody_sees test_court_find.py:HiddenFarLine.test_no_place_of_the_zone_has_an_error test_court_find.py:HiddenFarLine.test_the_length_is_asked_with_what_is_free test_court_find.py:HiddenFarLine.test_a_court_of_another_length_is_refused test_court_find.py:HiddenFarLine.test_no_far_end_is_refused test_court_find.py:HiddenFarLine.test_a_shifted_scaled_or_mirrored_court_is_refused test_court_find.py:HiddenFarLine.test_a_wrong_court_of_the_whole_film_calls_the_witness test_court_find.py:HiddenFarLine.test_where_the_net_is test_court_find.py:HiddenFarLine.test_only_what_lies_on_the_band_goes test_court_find.py:HiddenFarLine.test_a_phone_that_slid_into_the_band test_court_find.py:HiddenFarLine.test_a_film_from_there test_court_find.py:Geometry", "ubuntu:24.04", "bash", "scripts/highlights/modal/rehearse.sh"], { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"], maxBuffer: 64 * 1024 * 1024, timeout: 15 * 60 * 1000 });
    writeSync(1, "\nREHEARSAL BEGIN\n" + (r.stdout ?? "") + "\n" + (r.stderr ?? "") + "\nREHEARSAL END exit " + r.status + "\n");
    expect(r.status).toBe(0);
  }, 15.5 * 60 * 1000);
});
