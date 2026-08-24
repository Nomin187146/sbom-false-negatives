#!/usr/bin/env bash
#
# extract_versions.sh
# ===================
# Build the material for the version-ranking experiment.
#
# The chapter's datasets hold the build pipeline variable and, in the Fedora
# case, hold the upstream version constant. None of them does the reverse, so
# nothing so far measures what a version gap alone costs. This script supplies
# the missing material: the same package at three consecutive Debian releases,
# and a fourth build from Ubuntu to serve as the target.
#
#   references   debian:bullseye-slim, debian:bookworm-slim, debian:trixie-slim
#   targets      ubuntu:22.04 and ubuntu:24.04
#
# The question the experiment asks is whether comparing a target against three
# candidate versions ranks the right one first. Two things make that harder
# than it sounds, and both are deliberate. The target comes from a different
# packaging pipeline, so the comparison must survive a build difference before
# it can rank versions at all; and which reference is *correct* is not assumed
# here but derived afterwards from the recorded versions, since the alignment
# between an Ubuntu release and a Debian one is not fixed.
#
# Nothing is installed on the host. Each container installs one package, the
# binary is copied out through a mounted directory, and the container is
# discarded.
#
#     bash poc/extract_versions.sh
#
# Writes binaries to poc/versions/<label>/<binary> and a manifest to
# poc/versions/versions.csv.

set -u

OUT="$(cd "$(dirname "$0")" && pwd)/versions"
mkdir -p "$OUT"
MANIFEST="$OUT/versions.csv"
: > "$MANIFEST"
echo "binary,package,label,role,version" >> "$MANIFEST"

# "apt_package binary_name" --- the binary name is what lands on PATH, which
# is frequently not the package name.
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
  "bzip2 bzip2"
  "diffutils diff"
)

# label|image|role
SOURCES=(
  "bullseye|debian:bullseye-slim|reference"
  "bookworm|debian:bookworm-slim|reference"
  "trixie|debian:trixie-slim|reference"
  "ubuntu2204|ubuntu:22.04|target"
  "ubuntu2404|ubuntu:24.04|target"
)

command -v docker >/dev/null 2>&1 || { echo "docker not on PATH"; exit 1; }
docker info >/dev/null 2>&1 || { echo "docker daemon not running"; exit 1; }

for src in "${SOURCES[@]}"; do
  label="${src%%|*}"; rest="${src#*|}"
  image="${rest%%|*}"; role="${rest##*|}"
  dest="$OUT/$label"
  mkdir -p "$dest"

  echo
  echo "=== $label  ($image, $role)"
  docker pull -q "$image" >/dev/null 2>&1 || {
    echo "   pull failed, skipping"; continue; }

  for entry in "${PKGS[@]}"; do
    pkg="${entry%% *}"; bin="${entry##* }"
    printf '   %-10s ' "$pkg"

    # One container per package. Installing them together would be faster but
    # would let one unavailable package abort the rest, and a suite that has
    # dropped a package is a normal outcome here rather than an error.
    out=$(docker run --rm -v "$dest:/out" "$image" bash -c "
        set -e
        apt-get update -qq >/dev/null 2>&1
        DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
            --no-install-recommends $pkg >/dev/null 2>&1
        p=\$(command -v $bin) || exit 3
        [ -f \"\$p\" ] || exit 3
        cp \"\$p\" /out/$bin
        dpkg-query -W -f='\${Version}' $pkg
    " 2>/dev/null)

    if [ -z "$out" ]; then
      echo "unavailable"
      continue
    fi
    echo "$out"
    echo "$bin,$pkg,$label,$role,$out" >> "$MANIFEST"
  done
done

echo
echo "manifest: ${MANIFEST#"$(cd "$(dirname "$0")/../.." && pwd)/"}"
echo
echo "Next:  python3 poc/version_ranking.py"
