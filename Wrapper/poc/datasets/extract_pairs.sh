#!/usr/bin/env bash
#
# extract_pairs.sh
# ================
# For each package in PKGS, install it in TWO different distributions
# (debian:bookworm-slim and ubuntu:22.04) and copy the resulting binary
# out. The two distributions build the same upstream source with different
# compilers, flags and patches, so each pair is the same software from two
# different build pipelines. This is the input for the multi-facet
# proof-of-concept in run_poc.py.
#
# Requires Docker. Writes binaries to poc/bins/ and versions to
# poc/bins/versions.csv.
#
# Usage:  bash poc/extract_pairs.sh

set -u
OUT="$(cd "$(dirname "$0")" && pwd)/bins"
mkdir -p "$OUT"
: > "$OUT/versions.csv"
echo "binary,distro,version" >> "$OUT/versions.csv"

# "apt_package binary_name"  (binary name is what lands on PATH)
PKGS=(
  "curl curl"
  "wget wget"
  "gzip gzip"
  "xz-utils xz"
  "zstd zstd"
  "sqlite3 sqlite3"
  "jq jq"
  "nano nano"
  "openssl openssl"
  "gnupg gpg"
)

# label -> image  (a function instead of an associative array, so this
# works on the bash 3.2 that macOS still ships as /bin/bash)
img_for() {
  case "$1" in
    debian) echo "debian:bookworm-slim" ;;
    ubuntu) echo "ubuntu:22.04" ;;
    *) echo "" ;;
  esac
}

extract() {           # $1 = image, $2 = label, $3 = apt pkg, $4 = binary
  local img="$1" label="$2" pkg="$3" bin="$4"
  docker run --rm -v "$OUT:/out" "$img" bash -c "
    set -e
    apt-get update -qq >/dev/null 2>&1
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq '$pkg' >/dev/null 2>&1
    p=\$(command -v '$bin' || true)
    if [ -n \"\$p\" ] && [ -f \"\$(readlink -f \$p)\" ]; then
      cp \"\$(readlink -f \$p)\" '/out/${bin}__${label}'
      v=\$(dpkg -s '$pkg' 2>/dev/null | awk -F': ' '/^Version/{print \$2}')
      echo '${bin},${label},'\"\$v\" >> /out/versions.csv
    else
      echo '${bin},${label},NOT_FOUND' >> /out/versions.csv
    fi
  " 2>/dev/null
}

for entry in "${PKGS[@]}"; do
  set -- $entry
  pkg="$1"; bin="$2"
  echo "== $pkg ($bin) =="
  for label in debian ubuntu; do
    echo "   installing in $label ..."
    extract "$(img_for "$label")" "$label" "$pkg" "$bin"
  done
done

echo
echo "Done. Binaries in $OUT"
echo "Now run:  python3 poc/run_poc.py"
