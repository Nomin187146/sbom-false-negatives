#!/usr/bin/env bash
#
# build_source_ladder.sh
# ======================
# Compile three upstream versions of each package in ONE fixed environment.
#
# This exists to fix the confound in extract_versions.sh. There, the three
# candidate versions came from three Debian suites, and a Debian suite changes
# its packages and its toolchain together --- so a score that tracked "newer
# suite" could not be told from one that tracked "newer version". On the Ubuntu
# 24.04 targets the code facet chose trixie every time, whatever the right
# answer was, and the material could not say why.
#
# Here the three versions are compiled side by side in one container, with one
# compiler and one set of flags. The references then differ in exactly one
# thing: the upstream source. The targets are the distribution's own apt builds
# of the same three versions, already extracted by extract_versions.sh.
#
#   references   source builds of v1, v2, v3   one toolchain, three versions
#   targets      apt builds of v1, v2, v3      poc/versions/{bullseye,...}
#
# For any one target the source-versus-apt build difference is the same across
# all three candidates, so it cannot tilt the ranking towards one of them. That
# is the property the earlier design lacked.
#
# The versions are chosen to match what Debian ships, so every target has an
# exact counterpart and nothing is unscoreable.
#
#     bash poc/build_source_ladder.sh              # everything
#     bash poc/build_source_ladder.sh gzip xz      # a subset
#
# Writes poc/source_ladder/<package>/<version> and a manifest beside them.
# Needs Docker. Each build runs in its own container so one failure does not
# stop the rest; failures are listed at the end rather than hidden.

set -u

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/poc/datasets/source_ladder"
BUILDER="debian:bookworm-slim"
mkdir -p "$OUT"
MANIFEST="$OUT/manifest.csv"

# package | binary | version | tarball url | build command | binary inside tree
#
# Versions match Debian bullseye, bookworm and trixie respectively, so each
# apt build has an exact source counterpart. bzip2 is deliberately absent: it
# is 1.0.8 in all three suites, so there is no ladder to climb, which is
# itself worth stating rather than working around.
RECIPES=(
"gzip|gzip|1.10|https://ftp.gnu.org/gnu/gzip/gzip-1.10.tar.gz|./configure --quiet && make -s|gzip"
"gzip|gzip|1.12|https://ftp.gnu.org/gnu/gzip/gzip-1.12.tar.gz|./configure --quiet && make -s|gzip"
"gzip|gzip|1.13|https://ftp.gnu.org/gnu/gzip/gzip-1.13.tar.gz|./configure --quiet && make -s|gzip"

# xz 5.2.5 is the one recipe that cannot use a GitHub release asset: the
# tarballs for that tag were removed from the tukaani-project repository after
# the 2024 backdoor, and the URL now 404s. Debian's archive still carries the
# upstream orig tarball, which is the same bytes upstream published. Several
# mirrors are listed and tried in turn --- see the fallback loop below.
"xz|xz|5.2.5|http://deb.debian.org/debian/pool/main/x/xz-utils/xz-utils_5.2.5.orig.tar.xz http://archive.debian.org/debian/pool/main/x/xz-utils/xz-utils_5.2.5.orig.tar.xz https://fossies.org/linux/misc/xz-5.2.5.tar.gz|./configure --quiet --disable-shared && make -s|src/xz/xz"
"xz|xz|5.4.1|https://github.com/tukaani-project/xz/releases/download/v5.4.1/xz-5.4.1.tar.gz|./configure --quiet --disable-shared && make -s|src/xz/xz"
"xz|xz|5.8.1|https://github.com/tukaani-project/xz/releases/download/v5.8.1/xz-5.8.1.tar.gz|./configure --quiet --disable-shared && make -s|src/xz/xz"

"zstd|zstd|1.4.8|https://github.com/facebook/zstd/releases/download/v1.4.8/zstd-1.4.8.tar.gz|make -s -j2 zstd|programs/zstd"
"zstd|zstd|1.5.4|https://github.com/facebook/zstd/releases/download/v1.5.4/zstd-1.5.4.tar.gz|make -s -j2 zstd|programs/zstd"
"zstd|zstd|1.5.7|https://github.com/facebook/zstd/releases/download/v1.5.7/zstd-1.5.7.tar.gz|make -s -j2 zstd|programs/zstd"

"sqlite3|sqlite3|3.34.1|https://www.sqlite.org/2021/sqlite-autoconf-3340100.tar.gz|./configure --quiet && make -s|sqlite3"
"sqlite3|sqlite3|3.40.1|https://www.sqlite.org/2022/sqlite-autoconf-3400100.tar.gz|./configure --quiet && make -s|sqlite3"
"sqlite3|sqlite3|3.46.1|https://www.sqlite.org/2024/sqlite-autoconf-3460100.tar.gz|./configure --quiet && make -s|sqlite3"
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
  echo "# source ladder built $(date '+%Y-%m-%d %H:%M:%S')"
  echo "# builder image: $BUILDER   host arch: $(uname -m)"
  echo "# every version below was compiled in that one image, so the"
  echo "# references differ in upstream source and in nothing else."
  echo
  echo "package,binary,version,sha256"
} >> "$MANIFEST"

built=0; failed=()
for r in "${RECIPES[@]}"; do
  IFS='|' read -r pkg bin ver url cmd inner <<< "$r"
  wanted "$pkg" || continue
  dest="$OUT/$pkg"; mkdir -p "$dest"
  printf '%-9s %-8s ' "$pkg" "$ver"

  # One container per build. Slower than batching, but a package whose
  # tarball has moved fails on its own line instead of aborting the ladder.
  if docker run --rm -v "$dest:/out" "$BUILDER" bash -c "
        set -e
        apt-get update -qq >/dev/null 2>&1
        DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
            --no-install-recommends build-essential ca-certificates curl \
            xz-utils \
            >/dev/null 2>&1
        cd /tmp
        # A recipe may list several mirrors; the first that answers wins.
        got=0
        for u in $url; do
          curl -fsSL \"\$u\" -o s.tar && got=1 && break
        done
        [ \$got -eq 1 ] || { echo 'no mirror answered'; exit 1; }
        # tar xf, not xzf: the mirrors differ in compression and the archive
        # format is not the thing under test.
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
  echo "the version --- a missing rung makes the ladder uneven."
fi
echo
echo "Next:  python3 poc/version_ranking_source.py"
