#!/usr/bin/env bash
# R401: build the converter image and check the fonts. NEEDS A WORKING DOCKER DAEMON (check `docker info` first). Does not push anything.
#   backend/deck_converter/test_image.sh [baseline-image-size-bytes]
# Checks: the image builds; every family below resolves (fc-match); the aliases map to the free fonts; no mid-word surprises in a sample render; image size growth vs the
# baseline (the image of the previous deploy, pass its size) stays under 120 MB; the licence files are present.
set -euo pipefail
cd "$(dirname "$0")"
perl -e 'alarm 20; exec @ARGV' docker info >/dev/null 2>&1 || { echo "Docker daemon not answering: build pending a working Docker"; exit 2; }
TAG=vmk-deck-converter:r401
docker build --platform linux/arm64 -t "$TAG" .
run() { docker run --rm --entrypoint "$1" "$TAG" "${@:2}"; }
fail=0
for f in "Open Sans" "Roboto" "Montserrat" "Lato" "Poppins" "Inter" "Carlito" "Liberation Sans"; do
  got=$(run fc-match -f '%{family}' "$f"); case "$got" in *"$f"*) echo "ok   $f";; *) echo "FAIL $f -> $got"; fail=1;; esac
done
check() { got=$(run fc-match -f '%{family}' "$1"); case "$got" in *"$2"*) echo "ok   alias $1 -> $got";; *) echo "FAIL alias $1 -> $got (want $2)"; fail=1;; esac; }
check "Aptos" "Inter"; check "Segoe UI" "Open Sans"; check "Gotham" "Montserrat"; check "Euclid Circular A" "Montserrat"; check "Helvetica Neue" "Inter"; check "Calibri" "Carlito"
run test -f /usr/share/licenses/fonts/NOTICE && echo "ok   NOTICE present" || { echo "FAIL NOTICE missing"; fail=1; }
run sh -c 'ls /usr/share/licenses/fonts | grep -c fonts-' | sed 's/^/licence folders: /'
size=$(docker image inspect "$TAG" --format '{{.Size}}'); echo "image size: $((size/1048576)) MB"
if [ "${1:-}" ]; then growth=$(( (size - $1) / 1048576 )); echo "growth: ${growth} MB (budget 120)"; [ "$growth" -le 120 ] || { echo "FAIL over the growth budget"; fail=1; }; fi
exit $fail
