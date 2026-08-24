#!/usr/bin/env bash
#
# build_source_targets.sh
# =======================
# A second build of each ladder version, changed in ONE knob: optimisation.
#
# build_source_ladder.sh compiled the three references with the distribution
# default (-O2, or -O3 for zstd). This compiles the SAME three versions again
# in the SAME container, differing only in that the optimiser is set to -O1.
# The result is a target that shares a version with exactly one reference but
# is NOT byte-identical to it, so the diagonal of the ranking matrix is a real
# comparison rather than a file matched against its own copy.
#
# Why this over "same flags". If the target were compiled with the reference's
# own flags it would be byte-identical to that reference, the score would be a
# trivial 100, and the diagonal would win for free. A one-step optimisation
# change breaks the byte-identity while leaving version the dominant difference.
#
# The build gap is UNIFORM across candidates. For a given target every one of
# the three references was built at the same default level, so the -O1-vs-
# default difference is identical against all three and cannot tilt the ranking
# towards any of them --- the same property the apt targets have.
#
#     bash poc/build_source_targets.sh            # everything
#     bash poc/build_source_targets.sh gzip xz    # a subset
#
# Writes poc/source_targets/<package>/<version> and a manifest beside them.
# Needs Docker. Pair with build_source_ladder.sh (the references) and score
# both target sets with version_ranking_targets.py.

set -u

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/poc/datasets/source_targets"
BUILDER="debian:bookworm-slim"
OPT="-O1"                       # the one knob; references used the default
mkdir -p "$OUT"
MANIFEST="$OUT/manifest.csv"

# package | binary | version | tarball url | build command | binary inside tree
#
# Identical to build_source_ladder.sh in every field EXCEPT the build command,
# which injects CFLAGS="-O1" (for zstd's make, a CFLAGS override). Everything
# else --- source, container, strip --- matches, so the only difference from
# the corresponding reference is the optimisation level.
RECIPES=(
"gzip|gzip|1.10|https://ftp.gnu.org/gnu/gzip/gzip-1.10.tar.gz|./configure --quiet CFLAGS=\"$OPT\" && make -s|gzip"
"gzip|gzip|1.12|https://ftp.gnu.org/gnu/gzip/gzip-1.12.tar.gz|./configure --quiet CFLAGS=\"$OPT\" && make -s|gzip"
"gzip|gzip|1.13|https://ftp.gnu.org/gnu/gzip/gzip-1.13.tar.gz|./configure --quiet CFLAGS=\"$OPT\" && make -s|gzip"

"xz|xz|5.2.5|http://deb.debian.org/debian/pool/main/x/xz-utils/xz-utils_5.2.5.orig.tar.xz http://archive.debian.org/debian/pool/main/x/xz-utils/xz-utils_5.2.5.orig.tar.xz https://fossies.org/linux/misc/xz-5.2.5.tar.gz|./configure --quiet --disable-shared CFLAGS=\"$OPT\" && make -s|src/xz/xz"
"xz|xz|5.4.1|https://github.com/tukaani-project/xz/releases/download/v5.4.1/xz-5.4.1.tar.gz|./configure --quiet --disable-shared CFLAGS=\"$OPT\" && make -s|src/xz/xz"
"xz|xz|5.8.1|https://github.com/tukaani-project/xz/releases/download/v5.8.1/xz-5.8.1.tar.gz|./configure --quiet --disable-shared CFLAGS=\"$OPT\" && make -s|src/xz/xz"

"zstd|zstd|1.4.8|https://github.com/facebook/zstd/releases/download/v1.4.8/zstd-1.4.8.tar.gz|make -s -j2 CFLAGS=\"$OPT\" zstd|programs/zstd"
"zstd|zstd|1.5.4|https://github.com/facebook/zstd/releases/download/v1.5.4/zstd-1.5.4.tar.gz|make -s -j2 CFLAGS=\"$OPT\" zstd|programs/zstd"
"zstd|zstd|1.5.7|https://github.com/facebook/zstd/releases/download/v1.5.7/zstd-1.5.7.tar.gz|make -s -j2 CFLAGS=\"$OPT\" zstd|programs/zstd"

"sqlite3|sqlite3|3.34.1|https://www.sqlite.org/2021/sqlite-autoconf-3340100.tar.gz|./configure --quiet CFLAGS=\"$OPT\" && make -s|sqlite3"
"sqlite3|sqlite3|3.40.1|https://www.sqlite.org/2022/sqlite-autoconf-3400100.tar.gz|./configure --quiet CFLAGS=\"$OPT\" && make -s|sqlite3"
"sqlite3|sqlite3|3.46.1|https://www.sqlite.org/2024/sqlite-autoconf-3460100.tar.gz|./configure --quiet CFLAGS=\"$OPT\" && make -s|sqlite3"
)

WANT=("$@")
wanted() {
  [ ${#WANT[@]} -eq 0 ] && return 0
  for w in "${WANT[@]}"; do [ "$w" = "$1" ] && return 0; done
  return 1
}

command -v docker >/dev/null 2>&1 || { echo "docker not on PATH"; exit 1; }
docker info >/dev/null 2>&1 || { echo "docker daemon not running"; exit 1; }
docker pull -q "$BUILDER" >/dev/null 2>&1 || { echo "cannot pull $BUILDER"; exit 1; }

: > "$MANIFEST"
{
  echo "# source TARGETS built $(date '+%Y-%m-%d %H:%M:%S')"
  echo "# builder image: $BUILDER   host arch: $(uname -m)   opt: $OPT"
  echo "# a second build of each ladder version, differing from the reference"
  echo "# only in optimisation level, so the ranking diagonal is non-trivial."
  echo
  echo "package,binary,version,sha256"
} >> "$MANIFEST"

built=0; failed=()
for r in "${RECIPES[@]}"; do
  IFS='|' read -r pkg bin ver url cmd inner <<< "$r"
  wanted "$pkg" || continue
  dest="$OUT/$pkg"; mkdir -p "$dest"
  printf '%-9s %-8s ' "$pkg" "$ver"

  if docker run --rm -v "$dest:/out" "$BUILDER" bash -c "
        set -e
        apt-get update -qq >/dev/null 2>&1
        DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
            --no-install-recommends build-essential ca-certificates curl \
            xz-utils \
            >/dev/null 2>&1
        cd /tmp
        got=0
        for u in $url; do
          curl -fsSL \"\$u\" -o s.tar && got=1 && break
        done
        [ \$got -eq 1 ] || { echo 'no mirror answered'; exit 1; }
        mkdir -p src && tar xf s.tar -C src --strip-components=1
        cd src
        $cmd
        cp '$inner' /out/$ver
        strip /out/$ver 2>/dev/null || true
     " >/dev/null 2>&1; then
    sha=$(shasum -a 256 "$dest/$ver" 2>/dev/null | cut -d' ' -f1)
    echo "ok  ${sha:0:16}"
    echo "$pkg,$bin,$ver,$sha" >> "$MANIFEST"
    built=$((built+1))
  else
    echo "FAILED"
    failed+=("$pkg-$ver")
  fi
done

echo
echo "built $built binaries into ${OUT#"$ROOT"/}"
if [ ${#failed[@]} -gt 0 ]; then
  echo "failed: ${failed[*]}"
  echo "Usually a moved tarball. Fix that recipe's URL rather than dropping"
  echo "the version --- a missing rung makes the matrix uneven."
fi
echo
echo "Sanity check the diagonal is NOT byte-identical to the reference:"
echo "  for p in gzip xz zstd sqlite3; do for v in \$(ls poc/source_targets/\$p 2>/dev/null); do"
echo "    t=\$(shasum -a256 poc/source_targets/\$p/\$v|cut -d' ' -f1)"
echo "    r=\$(shasum -a256 poc/source_ladder/\$p/\$v 2>/dev/null|cut -d' ' -f1)"
echo "    [ \"\$t\" = \"\$r\" ] && echo \"  WARN \$p \$v identical to reference\"; done; done"
echo
echo "Next:  python3 poc/version_ranking_targets.py"
