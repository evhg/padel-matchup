#!/usr/bin/env bash
# The local gate: what every push must pass before it leaves the machine.
#   bash scripts/gate.sh                 typecheck, lint, schema vs migrations, the unit suite (about two minutes)
#   GATE_E2E=auto bash scripts/gate.sh   the same, then a build and the browser suites this change can break
#   GATE_E2E=levels bash scripts/gate.sh the same, but that one suite (a list works too: telegram,coach)
#   GATE_E2E=all bash scripts/gate.sh    the same, with every suite
#   GATE_LOOK=1 bash scripts/gate.sh     also draws a small reel with the whole look (scripts/highlights/test_look_reel.py)
# The Claude Code hook in .claude/settings.json runs this before any `git push` and blocks the push when it fails.
set -uo pipefail
cd "$(dirname "$0")/.."
log=$(mktemp)
trap 'rm -f "$log"' EXIT
step() {
  local name=$1; shift
  local t=$SECONDS
  if "$@" > "$log" 2>&1; then
    echo "✓ $name ($((SECONDS - t))s)"
  else
    echo "✗ $name ($((SECONDS - t))s)"
    # The browser step prints every suite before its summary, so its last 60 lines can hold no failed
    # check of an early suite: twice on 10 October a red run named no check at all. Each failed check
    # comes first, under its suite's header, then the tail as before.
    awk '/^=== /{s=$0} /^(✗ |failed:)/{if (s!=p) {print s; p=s} print}' "$log" | head -80
    tail -60 "$log"
    exit 1
  fi
}
# A branch started from a stale main is how a green pull request lands on a red main. Say so, never block:
# the fetch may be offline, and merging main is the author's call.
if git fetch -q origin main 2>/dev/null; then
  behind=$(git rev-list --count HEAD..origin/main 2>/dev/null || echo 0)
  [ "$behind" -gt 0 ] && echo "· origin/main is $behind commit(s) ahead: merge it before the pull request"
fi
step typecheck pnpm typecheck
step lint pnpm lint
step "schema vs migrations" bash scripts/check-migrations.sh
# The migration runner itself. Nothing else executes scripts/migrate.ts, so it reached production
# unrun and the first Migrate workflow run died inside esbuild, after the merge, with the database
# untouched. Two seconds proves the file compiles and runs.
step "migration runner runs" node scripts/check-migrate-runner.mjs
# The environment table is generated from the code that reads it, and the check that proves so had
# never been run by anything. Nine variables reached production undocumented before anybody noticed.
step "environment documented" node scripts/gen-docs.mjs --check
# One worker, in CI's order. `pnpm test` on its own runs files in parallel and is faster, but files
# then never share a process, so nothing one file leaves behind can reach the next — which is exactly
# the failure CI sees and the gate would not. Twenty-odd seconds here buys that whole class of red.
step "unit tests" pnpm vitest run --no-file-parallelism
# How many checks of the reel ran: without numpy many of them are left out, and that must be seen here.
grep -oE 'test_(reel_qa|look_plan|fast_points|film_clips|reel_colour).py: (ok|left out).*' "$log" | sed 's/^/· /'
# A made-up match through the whole look of the automatic reel, with real ffmpeg: about three minutes, so only when asked. It needs the fonts and
# an ffmpeg with drawtext (HL_HOME and PATH, see the test); TEST_THREADS holds it to a number of threads.
if [ "${GATE_LOOK:-}" = "1" ]; then
  py=${HL_PYTHON:-$HOME/kicksmash/venv/bin/python}; [ -x "$py" ] || py=python3
  step "look of the reel" "$py" scripts/highlights/test_look_reel.py
fi
# The runner of the reel on this computer: a small made-up film through the job's own steps, about two minutes on 2 cores (TEST_CORES). It needs numpy and an ffmpeg with zscale, so CI
# cannot run it. It runs when the branch touches the reel, or with GATE_RUNNER=1; GATE_RUNNER=0 leaves it out, and the line says so.
reel_py=${HL_PYTHON:-$HOME/kicksmash/venv/bin/python}; [ -x "$reel_py" ] || reel_py=python3
if [ "${GATE_RUNNER:-}" = 0 ] || { [ -z "${GATE_RUNNER:-}" ] && git diff --quiet origin/main... -- scripts/highlights 2>/dev/null && [ -z "$(git status --porcelain -- scripts/highlights)" ]; }; then
  echo "· the reel runner was not tested (no change in scripts/highlights, or GATE_RUNNER=0)"
else
  step "reel runner" "$reel_py" scripts/highlights/test_local_reel.py --together
  grep -o 'ok .* checks of the runner' "$log" | sed 's/^/· /'
  # The rules of the tall window, on numbers (15 seconds): numpy only, so CI cannot run it.
  step "tall window" "$reel_py" scripts/highlights/test_tallfollow.py
  grep -o 'ok .* checks' "$log" | sed 's/^/· test_tallfollow.py: /'
fi
if [ -n "${GATE_E2E:-}" ]; then
  suites=$GATE_E2E
  if [ "$suites" = "auto" ]; then
    suites=$(node scripts/suites.mjs 2>/dev/null || echo all)
    [ -z "$suites" ] && echo "· no browser suite can be broken by this change" || echo "· browser suites for this change: $suites"
  fi
  if [ -n "$suites" ]; then
    # One port for the build and the server it is tested on. Two gates on one machine each need their
    # own (E2E_PORT=3031 bash scripts/gate.sh), and e2e/run.mjs refuses a port somebody else holds.
    port=${E2E_PORT:-3001}
    step "production build" env APP_BASE_URL="http://localhost:$port" NEXT_TELEMETRY_DISABLED=1 pnpm build
    # What the build actually produced, not what the config says it should have. 18 MB of the test
    # database shipped inside every route for as long as no check read the build output.
    step "function weight" node scripts/check-bundle.mjs
    step "browser suites: $suites" env E2E_ONLY="$suites" E2E_PORT="$port" pnpm e2e
  fi
fi
# Last, because the browser suites only tear their server down as they finish: anything alive now was
# left behind, and a wait loop with no sleep is never anything but a mistake.
step "nothing left running" node scripts/check-strays.mjs
echo "gate passed"
