#!/usr/bin/env bash
#
# build.sh
# ========
# Build the validation7 addendum: two images, one check.
#
# The wrapper must be unchanged since round 6. That is the whole point of
# running this as an addendum rather than a new round --- the result only means
# something if it describes the same wrapper the eleven-image result describes.
#
#     bash images/validation7/build.sh
#
# Each image is tagged wrapper-val7/<id>:1 so a rebuild replaces rather than
# accumulates, and each digest is written to results/validation7/images.txt.

set -uo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/results/validation7"
mkdir -p "$OUT"
MANIFEST="$OUT/images.txt"

IMAGES=(
  python-unrecorded
  node-unrecorded
)

command -v docker >/dev/null 2>&1 || { echo "docker not on PATH"; exit 1; }
docker info >/dev/null 2>&1 || { echo "docker daemon not running"; exit 1; }

: > "$MANIFEST"
{
  echo "# validation7 addendum built $(date '+%Y-%m-%d %H:%M:%S')"
  echo "# host arch: $(uname -m)"
  echo
} >> "$MANIFEST"

failed=()
for id in "${IMAGES[@]}"; do
  tag="wrapper-val7/${id}:1"
  printf '>> %-20s ' "$id"
  if docker build -q -t "$tag" -f "$ROOT/images/validation7/Dockerfile.$id" \
        "$ROOT/images/validation7" > /tmp/val7-build.$$ 2>/tmp/val7-err.$$; then
    digest="$(cat /tmp/val7-build.$$)"
    echo "ok  $digest"
    echo "$tag  $digest" >> "$MANIFEST"
  else
    echo "FAILED"
    sed 's/^/     /' /tmp/val7-err.$$ | tail -15
    failed+=("$id")
  fi
  rm -f /tmp/val7-build.$$ /tmp/val7-err.$$
done

echo
if [ ${#failed[@]} -eq 0 ]; then
  echo "both images built; manifest in ${MANIFEST#"$ROOT"/}"
  echo
  echo "Each Dockerfile ends with an import check, so a successful build also"
  echo "confirms every package still loads with its metadata removed. If that"
  echo "step had failed the build would have failed here."
else
  echo "failed: ${failed[*]}"
  echo "Fix the Dockerfile, not the wrapper --- changing src/ now would"
  echo "detach this result from round 6."
  exit 1
fi
