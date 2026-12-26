#!/usr/bin/env bash
# A free rehearsal of the reel job (fastreel.py) on the system of its Modal images: no Modal, no secret, no film of a match. It ends with one line,
#   REHEARSAL OK    or    REHEARSAL FAILED: <what>
#
#   bash rehearse.sh            on a clean Ubuntu 24.04 (x86-64): the apt packages and the pip layers of the images, as fastreel.py names them, then all checks
#   bash rehearse.sh --local    on this computer, with the Python and the ffmpeg that are here (HL_PYTHON; FFBIN): only the checks
#
# The checks (rehearse.py): what the code asks of ffmpeg is there; a made-up 4K HLG film goes through the cut in software, the colours, the parts and the
# finish; the Python tests pass. REHEARSE_MODEL=1 also loads the open man/woman model from the net (600 MB) and once more without the net, as the image does.
# REHEARSE_DIR: where the packages and the font go (they stay there). The log may be public: the home folder reads as ~.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; HL="$(dirname "$HERE")"
LOCAL=0; [ "${1:-}" = "--local" ] && LOCAL=1
DIR="${REHEARSE_DIR:-${RUNNER_TEMP:-$HOME/.cache}/reel-rehearsal}"; mkdir -p "$DIR/home/fonts"
FAILED=()

quiet_home() { sed -u -e "s#${HOME%/}/#~/#g"; }
step() {      # step <name> <command ...>: runs it, and remembers a failure
  local name="$1" t=$SECONDS; shift
  echo; echo "== $name"
  if "$@" 2>&1 | quiet_home; then echo "-- $name: ok, $((SECONDS - t)) s"; else echo "-- $name: FAILED, $((SECONDS - t)) s"; FAILED+=("$name"); return 1; fi
}
finish() {
  echo
  if [ ${#FAILED[@]} -eq 0 ]; then echo "REHEARSAL OK"; exit 0; fi
  local all; all="$(printf '%s; ' "${FAILED[@]}")"; echo "REHEARSAL FAILED: ${all%; }"; exit 1
}

install_apt() {
  local sudo=(); [ "$(id -u)" -eq 0 ] || sudo=(sudo)
  "${sudo[@]}" apt-get update -qq && "${sudo[@]}" env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq $APT "python$PYTHON" "python$PYTHON-venv" curl ca-certificates >/dev/null && dpkg-query -W ffmpeg nodejs
}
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
versions() {
  "$PY" -c 'import sys, platform; print("Python", sys.version.split()[0], platform.system(), platform.machine())' && ffmpeg -hide_banner -version | head -1 &&
    "$PY" -c 'import cv2, numpy, scipy, onnxruntime, PIL, rembg, rtmlib; print("numpy", numpy.__version__, "scipy", scipy.__version__, "OpenCV", cv2.__version__, "contrib" if hasattr(cv2, "ximgproc") else "WITHOUT contrib", "onnxruntime", onnxruntime.__version__, "Pillow", PIL.__version__)'
}

if [ $LOCAL -eq 0 ]; then
  . /etc/os-release 2>/dev/null
  if [ "${ID:-}:${VERSION_ID:-}" != "ubuntu:24.04" ] || [ "$(uname -m)" != "x86_64" ]; then FAILED+=("this is not Ubuntu 24.04 on x86-64: use --local for the checks alone"); finish; fi
  if ! command -v python3 >/dev/null; then (apt-get update -qq && apt-get install -y -qq python3 >/dev/null) || { FAILED+=("no python3"); finish; }; fi
  LISTS="$(python3 -I "$HERE/rehearse.py" lists)" || { echo "$LISTS"; FAILED+=("the lists of the images"); finish; }
  eval "$LISTS"; echo "$LISTS"
  step "apt packages" install_apt || finish
  step "pip layers" install_pip || finish
  PY="$DIR/venv/bin/python"; export PATH="$DIR/venv/bin:/usr/bin:$PATH"      # /usr/bin: the ffmpeg and the node of apt, as on the images, before others that a machine has
else
  PY="${HL_PYTHON:-$HOME/kicksmash/venv/bin/python}"; [ -x "$PY" ] || PY="$(command -v python3)"
  for d in "${FFBIN:-}" /opt/homebrew/opt/ffmpeg-full/bin; do if [ -n "$d" ] && [ -x "$d/ffmpeg" ]; then export PATH="$d:$PATH"; break; fi; done
fi
[ $LOCAL -eq 1 ] && export REHEARSE_CORES="${REHEARSE_CORES:-2}"
export HL_HOME="$DIR/home" HL_PYTHON="$PY" PYTHONDONTWRITEBYTECODE=1

step "house font" house_font || finish
step "versions" versions
step "what the code asks of ffmpeg" "$PY" "$HERE/rehearse.py" ffmpeg
[ "${REHEARSE_MODEL:-0}" = 1 ] && step "man/woman model, then without the net" "$PY" "$HERE/rehearse.py" model
step "made-up film" "$PY" "$HERE/rehearse.py" film
step "Python tests" "$PY" "$HERE/rehearse.py" tests
finish
