#!/usr/bin/env bash
#
# extract_libs.sh
# ===============
# Like extract_pairs.sh, but for shared LIBRARIES instead of CLI binaries.
# Libraries are the population where the crypto code (and its constant
# tables) actually lives, so the constants facet can fire here, unlike the
# thin dynamically-linked CLI tools.
#
# For each library, install its package in debian:bookworm-slim and
# ubuntu:22.04, resolve the real (non-symlink) .so file, and copy it out.
#
# Requires Docker. Writes to poc/libs/ and poc/libs/versions.csv.
# Then run:  python3 poc/run_poc.py poc/libs
#
# Usage:  bash poc/extract_libs.sh

set -u
OUT="$(cd "$(dirname "$0")" && pwd)/libs"
mkdir -p "$OUT"
: > "$OUT/versions.csv"
echo "binary,distro,version" >> "$OUT/versions.csv"

img_for() {
  case "$1" in
    debian) echo "debian:bookworm-slim" ;;
    ubuntu) echo "ubuntu:22.04" ;;
    *) echo "" ;;
  esac
}

# "apt_package  soname  label"
#   soname = the file to locate inside the package
#   label  = stable name used for the output file and the comparison pair
# Two of these (libcrypto, libgcrypt) are crypto, so the constants facet
# should fire on them.
LIBS=(
  "libssl3 libcrypto.so.3 libcrypto"
  "libgcrypt20 libgcrypt.so.20 libgcrypt"
  "zlib1g libz.so.1 libz"
  "libsqlite3-0 libsqlite3.so.0 libsqlite3"
  "libzstd1 libzstd.so.1 libzstd"
  "liblzma5 liblzma.so.5 liblzma"
  "libpng16-16 libpng16.so.16 libpng16"
  "libxml2 libxml2.so.2 libxml2"
  "libbz2-1.0 libbz2.so.1.0 libbz2"
  "libcurl4 libcurl.so.4 libcurl"
)

extract() {           # $1 = image, $2 = label(distro), $3 = pkg, $4 = soname, $5 = outlabel
  local img="$1" distro="$2" pkg="$3" soname="$4" outlabel="$5"
  docker run --rm -v "$OUT:/out" "$img" bash -c "
    set -e
    apt-get update -qq >/dev/null 2>&1
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq '$pkg' >/dev/null 2>&1
    # Find the .so path, then resolve any symlink to the real file.
    p=\$(dpkg -L '$pkg' 2>/dev/null | grep -E '/$soname\$' | head -1)
    rf=\$(readlink -f \"\$p\" 2>/dev/null || true)
    if [ -n \"\$rf\" ] && [ -f \"\$rf\" ]; then
      cp \"\$rf\" '/out/${outlabel}__${distro}'
      v=\$(dpkg -s '$pkg' 2>/dev/null | awk -F': ' '/^Version/{print \$2}')
      echo '${outlabel},${distro},'\"\$v\" >> /out/versions.csv
    else
      echo '${outlabel},${distro},NOT_FOUND' >> /out/versions.csv
    fi
  " 2>/dev/null
}

for entry in "${LIBS[@]}"; do
  set -- $entry
  pkg="$1"; soname="$2"; outlabel="$3"
  echo "== $pkg ($outlabel) =="
  for distro in debian ubuntu; do
    echo "   installing in $distro ..."
    extract "$(img_for "$distro")" "$distro" "$pkg" "$soname" "$outlabel"
  done
done

echo
echo "Done. Libraries in $OUT"
echo "Now run:  python3 poc/run_poc.py poc/libs"
