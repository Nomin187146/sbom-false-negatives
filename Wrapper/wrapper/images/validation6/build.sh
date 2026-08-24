#!/usr/bin/env bash
#
# build.sh
# ========
# Build the validation6 corpus and record what was built.
#
# The corpus is held out from development, which means the wrapper must be
# fixed before the images exist, not adjusted once their results are known.
#
#     bash images/validation6/build.sh
#
# Every image is tagged wrapper-val6/<id>:1 so that a rebuild replaces rather
# than accumulates. The digest of each is written to results/validation6/
# images.txt, since a result is only reproducible if the image it came from
# can be identified later.

set -uo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/results/validation6"
mkdir -p "$OUT"
MANIFEST="$OUT/images.txt"

IMAGES=(
  clean-debian
  clean-duplicates
  clean-python
  source-compiled
  metadata-removed
  fabricated
  packed
  version-spoofed
  substituted-deep
  substituted-library
  combined
)

command -v docker >/dev/null 2>&1 || { echo "docker not on PATH"; exit 1; }
docker info >/dev/null 2>&1 || { echo "docker daemon not running"; exit 1; }

: > "$MANIFEST"
{
  echo "# validation6 corpus built $(date '+%Y-%m-%d %H:%M:%S')"
  echo "# host arch: $(uname -m)"
  echo
} >> "$MANIFEST"

failed=()
for id in "${IMAGES[@]}"; do
  tag="wrapper-val6/${id}:1"
  printf '>> %-18s ' "$id"
  if docker build -q -t "$tag" -f "$ROOT/images/validation6/Dockerfile.$id" \
        "$ROOT/images/validation6" > /tmp/val-build.$$ 2>/tmp/val-err.$$; then
    digest="$(cat /tmp/val-build.$$)"
    echo "ok  $digest"
    echo "$tag  $digest" >> "$MANIFEST"
  else
    echo "FAILED"
    sed 's/^/     /' /tmp/val-err.$$ | tail -15
    failed+=("$id")
  fi
  rm -f /tmp/val-build.$$ /tmp/val-err.$$
done

echo
if [ ${#failed[@]} -eq 0 ]; then
  echo "all ${#IMAGES[@]} images built; manifest in ${MANIFEST#"$ROOT"/}"
else
  echo "failed: ${failed[*]}"
  echo "Fix the Dockerfile, not the wrapper --- changing src/ now would make"
  echo "this held-out corpus in-sample."
  exit 1
fi
