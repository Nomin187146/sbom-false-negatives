#!/usr/bin/env bash
#
# compiled_vs_apt.sh
# ==================
# The compiled-from-source vs apt experiment, ten packages. For each, build an
# image that contains both a source-compiled binary and the distribution's apt
# build of the same package, then copy both out. This is the case the content
# check actually targets, harder than the debian-vs-ubuntu pairs because a
# hand-compiled binary can diverge from the distribution build much further
# than two distribution builds diverge from each other.
#
# Requires Docker. Writes to poc/compiled_vs_apt/. Then run:
#   python3 poc/run_poc.py poc/compiled_vs_apt compiled apt
#
# Usage:  bash poc/compiled_vs_apt.sh

set -u
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/poc/datasets/compiled_vs_apt"
DF="$ROOT/images/compiled-vs-apt"
mkdir -p "$OUT"
: > "$OUT/versions.csv"
echo "binary,build,version" >> "$OUT/versions.csv"

# run_one:
#   $1 label   $2 dockerfile   $3 compiled_path_in_image
#   $4 apt_package (for version + location)   $5 apt_locate_command
#   $6 compiled_version (the upstream tag built in the Dockerfile)
run_one() {
  local label="$1" dockerfile="$2" compiled="$3" aptpkg="$4" apt_locate="$5" cver="$6"
  local tag="cva-$label"
  echo "== $label =="
  echo "   building..."
  if ! docker build -q -f "$DF/$dockerfile" -t "$tag" "$DF" >/dev/null 2>&1; then
    echo "   BUILD FAILED (skipping)"; return
  fi
  cid=$(docker create "$tag")

  # compiled side
  docker cp "$cid:$compiled" "$OUT/${label}__compiled" 2>/dev/null \
    && echo "${label},compiled,${cver}" >> "$OUT/versions.csv" \
    || echo "   compiled copy failed"

  # apt side: resolve path and version inside the image
  apt_path=$(docker run --rm "$tag" bash -c "$apt_locate" 2>/dev/null | head -1)
  apt_ver=$(docker run --rm "$tag" bash -c "dpkg -s $aptpkg 2>/dev/null | awk -F': ' '/^Version/{print \$2}'" 2>/dev/null | head -1)
  if [ -n "$apt_path" ]; then
    docker cp "$cid:$apt_path" "$OUT/${label}__apt" 2>/dev/null \
      && echo "${label},apt,${apt_ver:-?}" >> "$OUT/versions.csv" \
      || echo "   apt copy failed"
  else
    echo "   could not locate apt build"
  fi
  docker rm "$cid" >/dev/null 2>&1
}

#         label       dockerfile           compiled path        apt pkg        apt locate command                                              compiled ver
run_one  "zlib"     "Dockerfile.zlib"     "/compiled/libz.so"     "zlib1g"       "readlink -f \$(dpkg -L zlib1g | grep -E '/libz.so.1\$' | head -1)"        "1.3.1"
run_one  "gzip"     "Dockerfile.gzip"     "/compiled/gzip"        "gzip"         "command -v gzip"                                                         "1.13"
run_one  "bzip2"    "Dockerfile.bzip2"    "/compiled/bzip2"       "bzip2"        "command -v bzip2"                                                        "1.0.8"
run_one  "lz4"      "Dockerfile.lz4"      "/compiled/lz4"         "lz4"          "command -v lz4"                                                          "1.9.4"
run_one  "zstd"     "Dockerfile.zstd"     "/compiled/zstd"        "zstd"         "command -v zstd"                                                         "1.5.6"
run_one  "xz"       "Dockerfile.xz"       "/compiled/xz"          "xz-utils"     "command -v xz"                                                           "5.4.6"
run_one  "sed"      "Dockerfile.sed"      "/compiled/sed"         "sed"          "command -v sed"                                                          "4.9"
run_one  "sqlite3"  "Dockerfile.sqlite3"  "/compiled/sqlite3"     "sqlite3"      "command -v sqlite3"                                                      "3.45.1"
run_one  "libpng"   "Dockerfile.libpng"   "/compiled/libpng16.so" "libpng16-16" "readlink -f \$(dpkg -L libpng16-16 | grep -E '/libpng16.so.16\$' | head -1)" "1.6.43"
run_one  "pcre2"    "Dockerfile.pcre2"    "/compiled/libpcre2.so" "libpcre2-8-0" "readlink -f \$(dpkg -L libpcre2-8-0 | grep -E '/libpcre2-8.so.0\$' | head -1)" "10.44"

echo
echo "Done. Binaries in $OUT"
echo "Now run:  python3 poc/run_poc.py poc/compiled_vs_apt compiled apt"
