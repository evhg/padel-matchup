#!/usr/bin/env node
// Decide whether a pull request needs the full web+Postgres unit suite or only the fast highlights/Python suite.
//
//   node scripts/ci-scope.mjs <base...HEAD>     prints "highlights" or "full"
//   node scripts/ci-scope.mjs --files a b       the same for explicit paths (git untouched)
//   node scripts/ci-scope.mjs --highlight-tests prints the space-separated vitest files for "highlights"
//
// Pessimistic default: empty diffs, git failures, or ANY file outside highlights/bench/docs return "full".
// Pushes to main always run "full" in .github/workflows/ci.yml.
import { execFileSync } from "node:child_process";
import { existsSync } from "node:fs";
import path from "node:path";

const root = path.resolve(path.dirname(new URL(import.meta.url).pathname), "..");

export const HIGHLIGHT_TEST_FILES = [
  "tests/highlights-python-ci.test.ts",
  "tests/portrait.test.ts",
  "tests/score-engine.test.ts",
  "tests/score-pipeline.test.ts",
  "tests/score-bridge.test.ts",
  "tests/pass1-score.test.ts",
  "tests/pass1-extract.test.ts",
  "tests/pass1-runner.test.ts",
  "tests/epidemic.test.ts",
  "tests/fastreel-report.test.ts",
  "tests/whole-film-reel.test.ts",
  "tests/movement.test.ts",
  "tests/reel-missing.test.ts",
  "tests/rules.test.ts",
  "tests/point-finder.test.ts",
];

const HIGHLIGHTS_ONLY_PATTERNS = [
  /^scripts\/(highlights|bench)\//,
  /^tests\/(highlights-python-ci|score-engine|score-pipeline|score-bridge|pass1-score|pass1-extract|pass1-runner|epidemic|fastreel-report|whole-film-reel|movement|reel-missing)\.test\.ts$/,
  /^(ROADMAP|AGENTS|CLAUDE)\.md$/,
  /^docs\//,
];

export function classifyFiles(files) {
  const clean = (files || []).map((f) => String(f || "").trim()).filter(Boolean);
  if (clean.length === 0) return "full";
  for (const file of clean) {
    if (!HIGHLIGHTS_ONLY_PATTERNS.some((re) => re.test(file))) return "full";
  }
  return "highlights";
}

function main() {
  const args = process.argv.slice(2);
  if (args.includes("--highlight-tests")) {
    const existing = HIGHLIGHT_TEST_FILES.filter((f) => existsSync(path.join(root, f)));
    process.stdout.write(existing.join(" ") + "\n");
    return;
  }
  const filesIdx = args.indexOf("--files");
  if (filesIdx !== -1) {
    process.stdout.write(classifyFiles(args.slice(filesIdx + 1)) + "\n");
    return;
  }
  const range = args[0];
  if (!range) {
    process.stdout.write("full\n");
    return;
  }
  try {
    const out = execFileSync("git", ["diff", "--name-only", range], { cwd: root, encoding: "utf8" });
    process.stdout.write(classifyFiles(out.split("\n")) + "\n");
  } catch {
    process.stdout.write("full\n");
  }
}

if (import.meta.url === `file://${process.argv[1]}`) main();
