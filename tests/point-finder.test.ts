import { execFileSync } from "node:child_process";
import { describe, expect, it } from "vitest";

// The point finder of the fast reel (scripts/highlights/point_finder.py). Its rules (warm-up, breaks, the reel list,
// when a film is refused) use the standard library only, so they run on every machine. The rest needs numpy, scipy
// and OpenCV: CI installs none of them, so that part runs only where they are (python3 -I must find them).
const python = (...args: string[]) => execFileSync("python3", ["-I", ...args], { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"] });

function hasPackages(): boolean {
  try {
    python("-c", "import numpy, scipy, cv2");
    return true;
  } catch {
    return false;
  }
}

describe("point finder", () => {
  it("passes the checks of its rules (scripts/highlights/test_point_finder_rules.py)", () => {
    expect(python("scripts/highlights/test_point_finder_rules.py").trim()).toMatch(/^ok \d+ checks$/);
  });

  it("passes the checks of the serve readers (scripts/highlights/test_score_readers.py)", () => {
    expect(python("scripts/highlights/test_score_readers.py").trim()).toMatch(/^ok \d+ checks$/);
  });

  it.skipIf(!hasPackages())(
    "passes the checks that need numpy, scipy and OpenCV (scripts/highlights/test_point_finder.py)",
    () => {
      expect(python("scripts/highlights/test_point_finder.py").trim()).toMatch(/^ok \d+ checks$/);
    },
    180_000,
  );
});
