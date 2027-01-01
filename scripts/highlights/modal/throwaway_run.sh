#!/usr/bin/env bash
# THROWAWAY, NOT FOR MAIN: the install steps of the rehearsal, then the named tests, four at once.
set -uo pipefail
cd /repo
REHEARSE_TESTS=0 REHEARSE_FILM=0 REHEARSE_IMAGES=0 bash scripts/highlights/modal/rehearse.sh | grep -E '^(-- |REHEARSAL|lime:)'
D=/tmp/reel-rehearsal
export PATH="$D/venv/bin:/usr/bin:$PATH" HL_HOME="$D/home" HL_PYTHON="$D/venv/bin/python" PYTHONDONTWRITEBYTECODE=1 TEST_THREADS=1 TEST_CORES=2 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
cd scripts/highlights
echo "install done at $SECONDS s, $(nproc) cores"
run() {
  local t=$SECONDS c out
  timeout 680 "$HL_PYTHON" $1 > "/tmp/out-$2.txt" 2>&1; c=$?
  out="RUN exit $c, $((SECONDS - t)) s: $1
$(grep -a -E 'DIAG|FAIL' "/tmp/out-$2.txt" | cut -c1-900 | head -n 80 | sed 's/^/     D /')
$(tail -n 30 "/tmp/out-$2.txt" | cut -c1-500 | sed 's/^/     | /')"
  echo "$out"
}
i=0
for j in "$@"; do
  i=$((i + 1)); run "$j" "$i" &
  while [ "$(jobs -rp | wc -l)" -ge 4 ]; do sleep 1; done
done
wait
echo "THROWAWAY END at $SECONDS s"
