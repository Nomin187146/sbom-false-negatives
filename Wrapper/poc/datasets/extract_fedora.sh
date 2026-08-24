#!/usr/bin/env bash
#
# extract_fedora.sh
# =================
# Debian vs Fedora pairs, the independent-build-pipeline case.
#
# Debian and Ubuntu are not independent: Ubuntu is Debian-derived and shares
# its packaging, much of its patch lineage and a closely related toolchain, so
# a Debian/Ubuntu pair understates how far two builds of the same source can
# diverge. Fedora is packaged by different maintainers, from different patch
# sets, with different configure options and hardening defaults, but still on
# glibc. That keeps the C library constant so the comparison isolates the
# build pipeline instead of also changing the libc.
#
# The script has two modes.
#
#   survey   Query the available version of every candidate package in Debian
#            and in each Fedora release, WITHOUT installing anything, and
#            report which pairs align on upstream version. Run this first.
#            Nothing is extracted.
#
#   extract  Install and copy out the binaries. By default only the pairs that
#            share an upstream version are kept, so the corpus does not
#            confound a build difference with a version difference.
#
# Requires Docker. Writes to poc/debian_vs_fedora/.
#
# Usage:
#   bash poc/extract_fedora.sh survey                     # all releases
#   bash poc/extract_fedora.sh survey 40                  # one release
#   bash poc/extract_fedora.sh extract 40                 # matched pairs only
#   bash poc/extract_fedora.sh extract 40 --all           # keep mismatches too
#
# Then:
#   python3 poc/confirm_algos.py --corpus debian_vs_fedora
#   python3 poc/confirm_algos.py --corpus debian_vs_fedora --matched-only

set -u

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/poc/datasets/debian_vs_fedora"

DEBIAN_IMG="${DEBIAN_IMG:-debian:bookworm-slim}"
# Debian bases to survey. Debian and Fedora track upstream on independent
# schedules, so how many packages agree on version depends as much on which
# Debian release is used as on which Fedora. Bookworm froze in 2023 and is
# several years behind current Fedora; trixie is much closer to Fedora 41-42.
# The survey tries each base against each release and reports the grid.
DEBIAN_IMAGES="${DEBIAN_IMAGES:-debian:bookworm-slim debian:trixie-slim}"
# Releases to survey. Older Fedora releases are end-of-life and their repos
# move to the archive mirror, so dnf may fail on them; the survey reports that
# as a query failure rather than a mismatch.
FEDORA_RELEASES="${FEDORA_RELEASES:-39 40 41 42}"

# ---------------------------------------------------------------------------
# Candidate packages.
#
# Fields:  label  debian_pkg  fedora_pkg  target
#   label       stable name used for the output files and the comparison pair
#   target      the binary name for a CLI tool, or the soname for a library
#
# Debian and Fedora split and name packages differently, so the mapping is
# explicit rather than inferred. Libraries are listed after the CLI tools.
# ---------------------------------------------------------------------------
# The Fedora field may list alternatives separated by a COMMA, tried in order.
# Fedora 40 replaced zlib with zlib-ng-compat, so a single name is not enough.
# The separator must not be a shell metacharacter: '|' was tried first and
# broke the query script.
# No field may contain whitespace, since the rows are split on it.
CANDIDATES=(
  # CLI binaries
  "gzip      gzip           gzip          gzip"
  "xz        xz-utils       xz            xz"
  "zstd      zstd           zstd          zstd"
  "bzip2     bzip2          bzip2         bzip2"
  "lz4       lz4            lz4           lz4"
  "sed       sed            sed           sed"
  "grep      grep           grep          grep"
  "diff      diffutils      diffutils     diff"
  "tar       tar            tar           tar"
  "gawk      gawk           gawk          gawk"
  "sqlite3   sqlite3        sqlite        sqlite3"
  "curl      curl           curl          curl"
  "jq        jq             jq            jq"
  "openssl   openssl        openssl       openssl"
  # shared libraries
  # Prefer plain zlib. Fedora 40+ ships zlib-ng-compat instead, which provides
  # the same soname but reports zlib-ng's own version (2.x), so it can never
  # version-match Debian's zlib (1.x) even though the ABI is compatible. When
  # only the compat package exists this row is expected to read "differs".
  "libz         zlib1g        zlib,zlib-ng-compat   libz.so.1"
  "libbz2       libbz2-1.0    bzip2-libs    libbz2.so.1.0"
  "liblzma      liblzma5      xz-libs       liblzma.so.5"
  "libzstd      libzstd1      libzstd       libzstd.so.1"
  "libsqlite3   libsqlite3-0  sqlite-libs   libsqlite3.so.0"
  "libpng16     libpng16-16   libpng        libpng16.so.16"
  "libxml2      libxml2       libxml2       libxml2.so.2"
  "libcurl      libcurl4      libcurl       libcurl.so.4"
  "libcrypto    libssl3       openssl-libs  libcrypto.so.3"
  "libgcrypt    libgcrypt20   libgcrypt     libgcrypt.so.20"
  "libpcre2     libpcre2-8-0  pcre2         libpcre2-8.so.0"
  "libffi       libffi8       libffi        libffi.so.8"
  "libexpat     libexpat1     expat         libexpat.so.1"
  "libcap       libcap2       libcap        libcap.so.2"
)

# ---------------------------------------------------------------------------
# Preflight. The version queries run inside containers and their stderr used to
# be discarded, which turned every possible cause into the same unhelpful
# "could not query Debian". Check the reachable causes explicitly instead.
# ---------------------------------------------------------------------------
preflight() {
  if ! command -v docker >/dev/null 2>&1; then
    cat <<'EOF'
ERROR: docker is not on PATH.

  macOS   install Docker Desktop, or:  brew install --cask docker
  Linux   https://docs.docker.com/engine/install/

This script needs Docker because it installs packages inside Debian and
Fedora images. Nothing is installed on the host.
EOF
    exit 1
  fi

  if ! docker info >/dev/null 2>&1; then
    cat <<'EOF'
ERROR: docker is installed but the daemon is not responding.

  macOS   start Docker Desktop and wait for the whale icon to settle
  Linux   sudo systemctl start docker
          (if you get a permission error, add yourself to the docker group:
           sudo usermod -aG docker "$USER", then log out and back in)

Verify with:  docker run --rm hello-world
EOF
    exit 1
  fi
}

# Pull an image up front so a network or tag problem is reported as itself
# rather than as an empty query result.
ensure_image() {
  local img="$1"
  if docker image inspect "$img" >/dev/null 2>&1; then
    return 0
  fi
  echo "   pulling $img ..."
  if ! docker pull -q "$img" >/dev/null 2>&1; then
    echo "ERROR: could not pull $img"
    echo "       Check the tag exists and that Docker has network access:"
    echo "         docker pull $img"
    return 1
  fi
}

# Keep only arguments that look like Fedora release numbers. This makes the
# script tolerant of a command line pasted together with its trailing comment,
# which otherwise arrives as a literal '#' and is taken for a release.
sanitise_releases() {
  local out=""
  for tok in "$@"; do
    case "$tok" in
      [0-9]|[0-9][0-9]|[0-9][0-9][0-9]) out="$out $tok" ;;
      *) [ -n "$tok" ] && echo "   (ignoring argument '$tok', not a release number)" >&2 ;;
    esac
  done
  echo "${out# }"
}

# strip epoch, Debian revision and repackaging markers to leave the upstream
# version, so a Debian version string can be compared with a Fedora one
upstream() {
  echo "$1" \
    | sed -E 's/^[0-9]+://' \
    | sed -E 's/[+~-](dfsg|deb|ubuntu|really)[^ ]*$//' \
    | sed -E 's/\.dfsg[^ ]*$//' \
    | sed -E 's/-[0-9]+(\+b[0-9]+)?$//'
}

# ---------------------------------------------------------------------------
# Version queries. Neither installs anything.
# ---------------------------------------------------------------------------

debian_versions() { debian_versions_for "$DEBIAN_IMG"; }

debian_versions_for() {      # $1 = image  -> "label<TAB>version" per line
  local img="$1" list=""
  for entry in "${CANDIDATES[@]}"; do
    set -- $entry
    list="$list $1:$2"
  done
  ensure_image "$img" || return 1
  local err out
  err="$(mktemp)"
  # The package list is passed as an ARGUMENT, not spliced into the script
  # text. Splicing meant any shell metacharacter in a package name became
  # syntax: the ',' alternatives below were once '|', which bash parsed as a
  # pipe. Passing data as data also lets the script be single-quoted, so none
  # of it needs backslash escaping.
  out="$(docker run --rm "$img" bash -c '
    apt-get update -qq >/dev/null 2>&1
    for pair in $1; do
      label=${pair%%:*}; pkg=${pair#*:}
      v=$(apt-cache show "$pkg" 2>/dev/null | awk -F": " "/^Version:/{print \$2; exit}")
      printf "%s\t%s\n" "$label" "${v:-QUERY_FAILED}"
    done
  ' _ "$list" 2>"$err")"
  if [ -z "$out" ] && [ -s "$err" ]; then
    echo "   docker said:" >&2; sed 's/^/     /' "$err" >&2
  fi
  rm -f "$err"
  printf '%s\n' "$out"
}

fedora_versions() {          # $1 = release  -> "label<TAB>version" per line
  local rel="$1" list=""
  for entry in "${CANDIDATES[@]}"; do
    set -- $entry
    list="$list $1:$3"
  done
  ensure_image "fedora:$rel" || return 1
  local err out
  err="$(mktemp)"
  # Two things matter in the query below.
  #
  # '%{VERSION}\n' rather than '%{VERSION}': repoquery prints one record per
  # matching package, and a package that has an update available matches twice,
  # once in the release repo and once in updates. Without the newline the two
  # versions are concatenated into a single meaningless string, which is how
  # '5.6.2' and '5.8.1' became '5.6.25.8.1'.
  #
  # --latest-limit 1 then keeps only the newest of those records, which is the
  # version an install would actually get.
  #
  # The package field may hold '|'-separated alternatives, tried in order, so
  # that a package renamed between Fedora releases is still found.
  out="$(docker run --rm "fedora:$rel" bash -c '
    for pair in $1; do
      label=${pair%%:*}; alts=${pair#*:}
      v=""
      old=$IFS; IFS=","
      for pkg in $alts; do
        IFS=$old
        v=$(dnf -q repoquery --latest-limit 1 --qf "%{VERSION}\n" "$pkg" 2>/dev/null | head -1)
        [ -n "$v" ] && break
        IFS=","
      done
      IFS=$old
      printf "%s\t%s\n" "$label" "${v:-QUERY_FAILED}"
    done
  ' _ "$list" 2>"$err")"
  if [ -z "$out" ] && [ -s "$err" ]; then
    echo "   docker said:" >&2; sed 's/^/     /' "$err" >&2
  fi
  rm -f "$err"
  printf '%s\n' "$out"
}

lookup() {                   # $1 = "label<TAB>ver" blob, $2 = label
  echo "$1" | awk -F'\t' -v k="$2" '$1==k{print $2; exit}'
}

# ---------------------------------------------------------------------------
# survey
# ---------------------------------------------------------------------------

# count matches for one (debian blob, fedora blob) pair; echoes "n<TAB>labels"
count_matches() {
  local deb="$1" fed="$2" n=0 matches=""
  for entry in "${CANDIDATES[@]}"; do
    set -- $entry
    local label="$1" dv fv du fu
    dv="$(lookup "$deb" "$label")"; fv="$(lookup "$fed" "$label")"
    [ -z "$dv" ] || [ -z "$fv" ] && continue
    [ "$dv" = "QUERY_FAILED" ] || [ "$fv" = "QUERY_FAILED" ] && continue
    du="$(upstream "$dv")"; fu="$(upstream "$fv")"
    if [ "$du" = "$fu" ]; then n=$((n+1)); matches="$matches $label"; fi
  done
  printf '%s\t%s\n' "$n" "${matches# }"
}

# reads the blobs from DEB_BLOB / FED_BLOB so the candidate loop can reuse $1
print_detail() {             # $1 debian image name   $2 fedora release
  printf '%-12s %-24s %-24s %s\n' "label" "$1" "fedora $2" "match"
  printf -- '-------------------------------------------------------------------------------\n'
  for entry in "${CANDIDATES[@]}"; do
    set -- $entry
    local label="$1" dv fv du fu mark
    dv="$(lookup "$DEB_BLOB" "$label")"; fv="$(lookup "$FED_BLOB" "$label")"
    du="$(upstream "${dv:-?}")"; fu="$(upstream "${fv:-?}")"
    if [ "$dv" = "QUERY_FAILED" ] || [ "$fv" = "QUERY_FAILED" ] \
       || [ -z "$dv" ] || [ -z "$fv" ]; then
      mark="unavailable"
    elif [ "$du" = "$fu" ]; then
      mark="MATCH"
    else
      mark="differs"
    fi
    printf '%-12s %-24s %-24s %s\n' "$label" "${dv:-?}" "${fv:-?}" "$mark"
  done
}

do_survey() {
  local releases="$1"
  local images="${DEBIAN_IMAGES}"
  echo "Debian bases  : $images"
  echo "Fedora        : $releases"
  echo "Candidates    : ${#CANDIDATES[@]}"
  echo
  echo "Both distributions are queried without installing anything. The grid"
  echo "below counts how many candidate packages agree on upstream version,"
  echo "because that count depends on which Debian release is used as much as"
  echo "on which Fedora."
  echo

  # cache each query once
  local tmp; tmp="$(mktemp -d)"
  for img in $images; do
    echo "Querying $img ..."
    debian_versions_for "$img" > "$tmp/deb_$(echo "$img" | tr '/:' '__')"
  done
  for rel in $releases; do
    echo "Querying fedora:$rel ..."
    fedora_versions "$rel" > "$tmp/fed_$rel"
  done
  echo

  # grid
  printf '%-24s' "matched / ${#CANDIDATES[@]}"
  for rel in $releases; do printf '%12s' "fedora $rel"; done
  printf '\n'
  printf -- '-------------------------------------------------------------------------------\n'
  # BEST_* are globals so 'auto' mode can extract without a second query
  BEST_N=-1; BEST_IMG=""; BEST_REL=""
  for img in $images; do
    printf '%-24s' "$img"
    local dfile="$tmp/deb_$(echo "$img" | tr '/:' '__')"
    for rel in $releases; do
      local r n
      r="$(count_matches "$(cat "$dfile")" "$(cat "$tmp/fed_$rel")")"
      n="${r%%	*}"
      printf '%12s' "$n"
      if [ "$n" -gt "$BEST_N" ]; then
        BEST_N="$n"; BEST_IMG="$img"; BEST_REL="$rel"
      fi
    done
    printf '\n'
  done
  echo

  if [ -z "$BEST_IMG" ]; then
    echo "No usable combination found."; rm -rf "$tmp"; exit 1
  fi

  DEB_BLOB="$(cat "$tmp/deb_$(echo "$BEST_IMG" | tr '/:' '__')")"
  FED_BLOB="$(cat "$tmp/fed_$BEST_REL")"
  echo "Detail for the best combination, $BEST_IMG against fedora:$BEST_REL"
  echo
  print_detail "$BEST_IMG" "$BEST_REL"
  echo
  local r; r="$(count_matches "$DEB_BLOB" "$FED_BLOB")"
  echo "matched: ${r#*	}"
  echo
  echo "==============================================================================="
  echo "Best alignment: $BEST_IMG vs fedora:$BEST_REL, $BEST_N matched."
  echo "Extract that combination with, exactly as written:"
  echo
  echo "  bash poc/extract_fedora.sh auto"
  echo
  echo "or pin it yourself:"
  echo "  DEBIAN_IMG=$BEST_IMG bash poc/extract_fedora.sh extract $BEST_REL"
  echo "==============================================================================="
  if [ "$BEST_N" -lt 6 ]; then
    cat <<EOF

NOTE: fewer than six matched pairs is a thin corpus. In order of preference:
  * survey more Fedora releases:
      FEDORA_RELEASES='39 40 41 42 43' bash poc/extract_fedora.sh survey
  * add a Debian base closer in age to the Fedora you want:
      DEBIAN_IMAGES='debian:bookworm-slim debian:trixie-slim debian:sid-slim' \\
        bash poc/extract_fedora.sh survey
  * extract with --all and report matched and unmatched pairs separately
    rather than pooling them, which is what the harness --matched-only flag
    is for.

Note also that some matches are not independent samples: bzip2 and libbz2
come from one upstream release, as do sqlite3 and libsqlite3. Count distinct
upstream projects, not rows, when reporting corpus size.
EOF
  fi
  rm -rf "$tmp"
}

# ---------------------------------------------------------------------------
# extract
# ---------------------------------------------------------------------------

run_extract() {              # runs a container, reports its stderr on failure
  local what="$1"; shift
  local err; err="$(mktemp)"
  if ! docker run --rm -v "$OUT:/out" "$@" 2>"$err"; then
    echo "   $what FAILED:"; sed 's/^/     /' "$err" | head -6
  elif [ -s "$err" ]; then
    sed 's/^/     /' "$err" | head -3
  fi
  rm -f "$err"
}

extract_debian() {           # $1 pkg  $2 target  $3 label
  # No 'set -e' here. A failed install used to abort the container before it
  # could record anything, so the package vanished from versions.csv with no
  # explanation. Each step now reports its own failure instead.
  run_extract debian "$DEBIAN_IMG" bash -c '
    pkg=$1; t=$2; label=$3
    apt-get update -qq >/dev/null 2>&1
    if ! DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "$pkg" >/dev/null 2>&1; then
      echo "apt-get install $pkg failed" >&2
      echo "$label,debian,INSTALL_FAILED" >> /out/versions.csv
      exit 0
    fi
    case "$t" in
      lib*.so*)  p=$(dpkg -L "$pkg" 2>/dev/null | grep -E "/$t\$" | head -1)
                 if [ -z "$p" ]; then
                   # Distributions disagree on how many version components the
                   # soname carries: Debian ships libbz2.so.1.0 where Fedora
                   # ships libbz2.so.1. Fall back to any soname with the same
                   # base and resolve the symlink to the real file.
                   base=${t%%.so*}
                   p=$(dpkg -L "$pkg" 2>/dev/null \
                       | grep -E "/${base}\.so(\.[0-9]+)*\$" | head -1)
                 fi
                 p=$(readlink -f "$p" 2>/dev/null) ;;
      *)         p=$(readlink -f "$(command -v "$t" 2>/dev/null)" 2>/dev/null) ;;
    esac
    v=$(dpkg-query -W -f="\${Version}" "$pkg" 2>/dev/null)
    if [ -n "$p" ] && [ -f "$p" ]; then
      cp "$p" "/out/${label}__debian"
      echo "$label,debian,$v" >> /out/versions.csv
    else
      echo "could not locate $t in $pkg" >&2
      echo "$label,debian,NOT_FOUND" >> /out/versions.csv
    fi
  ' _ "$1" "$2" "$3"
}

extract_fedora() {           # $1 pkg(|alts)  $2 target  $3 label  $4 release
  run_extract fedora "fedora:$4" bash -c '
    alts=$1; t=$2; label=$3
    chosen=""
    old=$IFS; IFS=","
    for p in $alts; do
      IFS=$old
      if dnf install -y -q "$p" >/dev/null 2>&1; then chosen=$p; break; fi
      IFS=","
    done
    IFS=$old
    if [ -z "$chosen" ]; then
      echo "dnf install failed for all of: $alts" >&2
      echo "$label,fedora,INSTALL_FAILED" >> /out/versions.csv
      exit 0
    fi
    case "$t" in
      lib*.so*)  p=$(rpm -ql "$chosen" 2>/dev/null | grep -E "/$t\$" | head -1)
                 if [ -z "$p" ]; then
                   # See the note in extract_debian: Fedora ships libbz2.so.1
                   # where Debian ships libbz2.so.1.0, so an exact soname match
                   # fails on one side or the other.
                   base=${t%%.so*}
                   p=$(rpm -ql "$chosen" 2>/dev/null \
                       | grep -E "/${base}\.so(\.[0-9]+)*\$" | head -1)
                 fi
                 p=$(readlink -f "$p" 2>/dev/null) ;;
      *)         p=$(readlink -f "$(command -v "$t" 2>/dev/null)" 2>/dev/null) ;;
    esac
    v=$(rpm -q --qf "%{VERSION}" "$chosen" 2>/dev/null)
    if [ -n "$p" ] && [ -f "$p" ]; then
      cp "$p" "/out/${label}__fedora"
      echo "$label,fedora,$v" >> /out/versions.csv
    else
      echo "could not locate $t in $chosen" >&2
      echo "$label,fedora,NOT_FOUND" >> /out/versions.csv
    fi
  ' _ "$1" "$2" "$3"
}

do_extract() {
  local rel="$1" keep_all="$2" dry="${3:-no}"

  echo "Resolving versions before extracting ..."
  echo "  debian : $DEBIAN_IMG"
  echo "  fedora : $rel"
  local deb fed
  deb="$(debian_versions)"; fed="$(fedora_versions "$rel")"
  # drop any progress chatter that ensure_image may have emitted
  deb="$(printf '%s\n' "$deb" | grep -F "$(printf '\t')" || true)"
  fed="$(printf '%s\n' "$fed" | grep -F "$(printf '\t')" || true)"

  if [ -z "$deb" ] || [ -z "$fed" ]; then
    echo
    echo "ERROR: the version query returned nothing."
    [ -z "$deb" ] && echo "  debian ($DEBIAN_IMG) returned no rows"
    [ -z "$fed" ] && echo "  fedora:$rel returned no rows"
    echo
    echo "Check the image runs at all:"
    [ -z "$deb" ] && echo "  docker run --rm $DEBIAN_IMG apt-cache show gzip | head -3"
    [ -z "$fed" ] && echo "  docker run --rm fedora:$rel dnf -q repoquery --latest-limit 1 --qf '%{VERSION}\\n' gzip"
    exit 1
  fi

  # Decide first and report the whole decision table, so a corpus of zero is
  # explained rather than merely observed.
  local keep="" n_match=0 n_diff=0 n_unavail=0
  echo
  printf '%-12s %-24s %-24s %s\n' "label" "debian" "fedora $rel" "decision"
  printf -- '-------------------------------------------------------------------------------\n'
  for entry in "${CANDIDATES[@]}"; do
    set -- $entry
    local label="$1" dv fv du fu
    dv="$(lookup "$deb" "$label")"; fv="$(lookup "$fed" "$label")"
    du="$(upstream "${dv:-?}")";    fu="$(upstream "${fv:-?}")"
    if [ "$dv" = "QUERY_FAILED" ] || [ "$fv" = "QUERY_FAILED" ] \
       || [ -z "$dv" ] || [ -z "$fv" ]; then
      n_unavail=$((n_unavail+1))
      printf '%-12s %-24s %-24s %s\n' "$label" "${dv:-?}" "${fv:-?}" "skip: unavailable"
    elif [ "$du" = "$fu" ]; then
      n_match=$((n_match+1)); keep="$keep $label"
      printf '%-12s %-24s %-24s %s\n' "$label" "$dv" "$fv" "EXTRACT (matched)"
    elif [ "$keep_all" = "yes" ]; then
      n_diff=$((n_diff+1)); keep="$keep $label"
      printf '%-12s %-24s %-24s %s\n' "$label" "$dv" "$fv" "EXTRACT (--all)"
    else
      n_diff=$((n_diff+1))
      printf '%-12s %-24s %-24s %s\n' "$label" "$dv" "$fv" "skip: version differs"
    fi
  done
  echo
  echo "matched $n_match, version-differs $n_diff, unavailable $n_unavail"

  if [ -z "$keep" ]; then
    cat <<EOF

Nothing to extract: no candidate agrees on upstream version for
$DEBIAN_IMG against fedora:$rel.

Options:
  * let the script choose the best pairing for you:
      bash poc/extract_fedora.sh auto
  * keep the mismatched pairs and separate them at analysis time:
      bash poc/extract_fedora.sh extract $rel --all
    then: python3 poc/confirm_algos.py --corpus debian_vs_fedora --matched-only
EOF
    exit 1
  fi

  if [ "$dry" = "yes" ]; then
    echo; echo "(dry run, nothing extracted). Would extract:$keep"
    return 0
  fi

  mkdir -p "$OUT"
  : > "$OUT/versions.csv"
  echo "binary,distro,version" >> "$OUT/versions.csv"

  echo
  local n=0
  for entry in "${CANDIDATES[@]}"; do
    set -- $entry
    local label="$1" dpkg_="$2" fpkg="$3" target="$4"
    case " $keep " in *" $label "*) ;; *) continue ;; esac
    echo "== $label =="
    echo "   debian ..."; extract_debian "$dpkg_" "$target" "$label"
    echo "   fedora ..."; extract_fedora "$fpkg" "$target" "$label" "$rel"
    n=$((n+1))
  done

  # Verify rather than assume: count the pairs that actually landed on disk.
  local complete=0 partial=""
  for entry in "${CANDIDATES[@]}"; do
    set -- $entry
    local label="$1"
    case " $keep " in *" $label "*) ;; *) continue ;; esac
    if [ -f "$OUT/${label}__debian" ] && [ -f "$OUT/${label}__fedora" ]; then
      complete=$((complete+1))
    elif [ -f "$OUT/${label}__debian" ] || [ -f "$OUT/${label}__fedora" ]; then
      partial="$partial $label"
    else
      partial="$partial $label(neither)"
    fi
  done

  echo
  echo "==============================================================================="
  echo "attempted $n, complete pairs on disk: $complete"
  [ -n "$partial" ] && echo "incomplete:$partial"
  echo "==============================================================================="

  if [ "$complete" -lt 2 ]; then
    cat <<EOF

Fewer than two complete pairs, so the harness will refuse to run.

Most likely causes, in order:
  * a package installs but the target file is named differently in one
    distro. Check by hand, e.g.:
      docker run --rm $DEBIAN_IMG bash -c \\
        'apt-get update -qq && apt-get install -y -qq zlib1g && dpkg -L zlib1g | grep so'
      docker run --rm fedora:$rel bash -c \\
        'dnf install -y -q zlib-ng-compat && rpm -ql zlib-ng-compat | grep so'
  * the bind mount is not writable. Check Docker Desktop file sharing covers
    $OUT
EOF
    exit 1
  fi

  echo
  echo "Next:"
  echo "  python3 poc/confirm_algos.py --corpus debian_vs_fedora --csv results/debian_vs_fedora.csv"
  echo
  echo "The harness reports the version table and any linkage mismatch before"
  echo "scoring, so check both before reading the numbers. A pair whose two"
  echo "sides declare different NEEDED libraries may not contain the same code"
  echo "at all, which is a different finding from a recognition failure."
}

# ---------------------------------------------------------------------------

MODE="${1:-survey}"
shift 2>/dev/null || true

# --all may appear anywhere; everything else is filtered to release numbers
KEEP_ALL="no"
ARGS=""
for a in "$@"; do
  if [ "$a" = "--all" ]; then KEEP_ALL="yes"; else ARGS="$ARGS $a"; fi
done
# shellcheck disable=SC2086
RELEASES="$(sanitise_releases $ARGS)"

case "$MODE" in
  survey)
    preflight
    do_survey "${RELEASES:-$FEDORA_RELEASES}"
    ;;
  auto)
    # Survey the grid, then extract the best combination without needing the
    # result to be copied back in by hand.
    preflight
    do_survey "${RELEASES:-$FEDORA_RELEASES}"
    echo
    echo "==============================================================================="
    echo "auto: extracting $BEST_IMG vs fedora:$BEST_REL"
    echo "==============================================================================="
    DEBIAN_IMG="$BEST_IMG"
    do_extract "$BEST_REL" "$KEEP_ALL"
    ;;
  extract|dry-run)
    preflight
    REL="${RELEASES%% *}"
    if [ -z "$REL" ]; then
      echo "usage: bash poc/extract_fedora.sh extract 41      (a release number)"
      exit 1
    fi
    [ "$MODE" = "dry-run" ] && do_extract "$REL" "$KEEP_ALL" "yes" \
                           || do_extract "$REL" "$KEEP_ALL" "no"
    ;;
  *)
    cat <<'EOF'
usage: bash poc/extract_fedora.sh MODE [release ...] [--all]

  auto      survey the Debian x Fedora grid, then extract the combination
            with the most version-matched packages. No arguments needed.
  survey    report the grid and stop. Installs nothing.
  extract   extract one named Fedora release.

Every line below can be pasted as written.

  bash poc/extract_fedora.sh auto
  bash poc/extract_fedora.sh survey
  bash poc/extract_fedora.sh survey 41 42
  bash poc/extract_fedora.sh extract 41
  bash poc/extract_fedora.sh extract 41 --all

To pin a Debian base, set it in front of the command:

  DEBIAN_IMG=debian:trixie-slim bash poc/extract_fedora.sh extract 42
EOF
    exit 1
    ;;
esac
