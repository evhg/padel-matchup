#!/usr/bin/env bash
# A free rehearsal of the reel job (fastreel.py) on the system of its Modal images: no Modal, no secret, no film of a match. It ends with one line,
#   REHEARSAL OK    or    REHEARSAL OK (skipped: <what>)    or    REHEARSAL FAILED: <what>
#
#   bash rehearse.sh            on a clean Ubuntu 24.04 (x86-64): the apt packages, the pinned ffmpeg and the pip layers of the images, as fastreel.py names them, then all checks,
#                               and one more Python for each image, from the pip list of that image alone (REHEARSE_IMAGES=0 leaves it out)
#   bash rehearse.sh --local    on this computer, with the Python and the ffmpeg that are here (HL_PYTHON; FFBIN): only the checks
#
# The checks (rehearse.py): what the code asks of ffmpeg is there; a made-up 4K HLG film goes through the cut in software, the colours, the parts and the
# finish; the Python tests pass; each image can import what its functions import. REHEARSE_MODEL=1 also loads the open man/woman model from the net (600 MB) and once more without the net, as the image does.
# In two halves, for a machine with little time: REHEARSE_TESTS=0 leaves out the Python tests, REHEARSE_FILM=0 the made-up film. Each half installs everything, and its last line names what it left out. REHEARSE_TEST_PART=2/3 runs the second third of the test runs only; the last line says so.
# REHEARSE_TEST_ONLY="test_gfx.py test_court_find.py:Films" runs these test files only, and of the long test of the court also one class, or one test of a class (test_court_find.py:Films.test_dark); the last line says that the others did not run.
# REHEARSE_DIR: where the packages and the font go (they stay there). The log may be public: the home folder reads as ~.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; HL="$(dirname "$HERE")"
LOCAL=0; [ "${1:-}" = "--local" ] && LOCAL=1
DIR="${REHEARSE_DIR:-${RUNNER_TEMP:-$HOME/.cache}/reel-rehearsal}"; mkdir -p "$DIR/home/fonts"
FAILED=(); SKIPPED=()

quiet_home() { sed -u -e "s#${HOME%/}/#~/#g"; }
step() {      # step <name> <command ...>: runs it, and remembers a failure
  local name="$1" t=$SECONDS; shift
  echo; echo "== $name"
  if "$@" 2>&1 | quiet_home; then echo "-- $name: ok, $((SECONDS - t)) s"; else echo "-- $name: FAILED, $((SECONDS - t)) s"; FAILED+=("$name"); return 1; fi
}
skip() {      # skip <name> <why>: says that this step does not run, here and in the last line
  echo; echo "== $1"; echo "-- $1: skipped, $2"; SKIPPED+=("$1")
}
finish() {
  echo; local all
  if [ ${#FAILED[@]} -eq 0 ]; then
    if [ ${#SKIPPED[@]} -eq 0 ]; then echo "REHEARSAL OK"; else all="$(printf '%s; ' "${SKIPPED[@]}")"; echo "REHEARSAL OK (skipped: ${all%; })"; fi
    exit 0
  fi
  all="$(printf '%s; ' "${FAILED[@]}")"; echo "REHEARSAL FAILED: ${all%; }"; exit 1
}

sudo=(); [ "$(id -u)" -eq 0 ] || sudo=(sudo)
install_apt() {
  "${sudo[@]}" apt-get update -qq && "${sudo[@]}" env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq $APT "python$PYTHON" "python$PYTHON-venv" curl ca-certificates >/dev/null && dpkg-query -W nodejs
}
install_ffmpeg() { "${sudo[@]}" sh -c "$FFMPEG_SETUP" && ffmpeg -version | head -n 1; }      # the command of the images itself: it checks the sum of the file and the version
install_pip() {      # the layers one after the other, as the images have them
  "python$PYTHON" -m venv "$DIR/venv" || return 1
  local i layer
  for ((i = 0; i < PIPS; i++)); do layer="PIP$i"; echo "pip install ${!layer}"; "$DIR/venv/bin/python" -m pip install --quiet --disable-pip-version-check --only-binary :all: ${!layer} || return 1; done
}
house_font() {      # Barlow Condensed (SIL Open Font License), the font that the job has in its store
  local w; for w in Medium SemiBold Bold ExtraBold ExtraBoldItalic; do
    [ -s "$DIR/home/fonts/BarlowCondensed-$w.ttf" ] || curl -sSfL --retry 3 -o "$DIR/home/fonts/BarlowCondensed-$w.ttf" "https://raw.githubusercontent.com/google/fonts/main/ofl/barlowcondensed/BarlowCondensed-$w.ttf" || return 1
  done; echo "5 files"
}

if [ $LOCAL -eq 0 ]; then
  . /etc/os-release 2>/dev/null
  if [ "${ID:-}:${VERSION_ID:-}" != "ubuntu:24.04" ] || [ "$(uname -m)" != "x86_64" ]; then FAILED+=("this is not Ubuntu 24.04 on x86-64: use --local for the checks alone"); finish; fi
  if ! command -v python3 >/dev/null; then (apt-get update -qq && apt-get install -y -qq python3 >/dev/null) || { FAILED+=("no python3"); finish; }; fi
  LISTS="$(python3 -I "$HERE/rehearse.py" lists)" || { echo "$LISTS"; FAILED+=("the lists of the images"); finish; }
  eval "$LISTS"; echo "$LISTS"
  step "apt packages" install_apt || finish
  step "pinned ffmpeg" install_ffmpeg || finish
  step "pip layers" install_pip || finish
  PY="$DIR/venv/bin/python"; export PATH="$DIR/venv/bin:/usr/bin:$PATH"      # /usr/bin: the node of apt and the pinned ffmpeg (FFMPEG_SETUP puts it there too), as on the images, before others that a machine has
  export REHEARSE_PYTHON="python$PYTHON"
else
  PY="${HL_PYTHON:-$HOME/kicksmash/venv/bin/python}"; [ -x "$PY" ] || PY="$(command -v python3)"
  for d in "${FFBIN:-}" /opt/homebrew/opt/ffmpeg-full/bin; do if [ -n "$d" ] && [ -x "$d/ffmpeg" ]; then export PATH="$d:$PATH"; break; fi; done
fi
[ $LOCAL -eq 1 ] && export REHEARSE_CORES="${REHEARSE_CORES:-2}"
export HL_HOME="$DIR/home" HL_PYTHON="$PY" PYTHONDONTWRITEBYTECODE=1

step "house font" house_font || finish
if [ $LOCAL -eq 1 ]; then step "versions" "$PY" "$HERE/rehearse.py" versions local; else step "versions" "$PY" "$HERE/rehearse.py" versions; fi
step "what the code asks of ffmpeg" "$PY" "$HERE/rehearse.py" ffmpeg
FILM_PY="$PY"
if [ "${REHEARSE_IMAGES:-$((1 - LOCAL))}" = 1 ]; then step "one Python for each image" "$PY" "$HERE/rehearse.py" images "$DIR/images" && FILM_PY="$DIR/images/image/bin/python"      # the film then runs with what its image has, and no more
else skip "one Python for each image" "REHEARSE_IMAGES=1 builds them"; fi
if [ "${REHEARSE_MODEL:-0}" = 1 ]; then step "man/woman model" "$PY" "$HERE/rehearse.py" model; else skip "man/woman model" "REHEARSE_MODEL=1 loads it"; fi
if [ "${REHEARSE_FILM:-1}" = 1 ]; then step "made-up film" "$FILM_PY" "$HERE/rehearse.py" film; else skip "made-up film" "REHEARSE_FILM=1 makes it"; fi
if [ "${REHEARSE_TESTS:-1}" = 1 ]; then step "Python tests" "$PY" "$HERE/rehearse.py" tests; [ -z "${REHEARSE_TEST_PART:-}" ] || SKIPPED+=("the Python tests outside part $REHEARSE_TEST_PART"); [ -z "${REHEARSE_TEST_ONLY:-}" ] || SKIPPED+=("the Python tests other than $REHEARSE_TEST_ONLY"); else skip "Python tests" "REHEARSE_TESTS=1 runs them"; fi
finish
