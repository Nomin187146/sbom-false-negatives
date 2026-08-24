#!/usr/bin/env bash
# Verify RQ3 OpenSSL binary-hash provenance (Figure 6.2) from the real images.
# Extracts the compiled target under /usr/local (NOT the base /usr/bin/openssl),
# hashes it, and maps it to the expected lane.

set -u

# --- expected figure hashes -------------------------------------------------
UNMOD=088097eb9d9022dab6d656f69484a96aa2a3f91b7bbdd815c0b3c556f004b957
STRIP=043f20582f9175bf75681cc947403142440ba5998f3064ed15556eeb6c73a120
UPX=98c37893e60358a0502c7c00c5796a7aa724abf74697bb651c58783e2a547aff

# --- images to check (edit to match `docker images | grep rq3-ssl`) ---------
IMAGES=(
  rq3-ssl-co-msb
  rq3-ssl-co-strip
  rq3-ssl-co-upx-corrected
  rq3-ssl-dp-slim
  rq3-ssl-dp-dls
  rq3-ssl-co-strip-dls
  rq3-ssl-co-dls
  rq3-ssl-co-slim
)

# sha256 helper (works whether you have sha256sum or only shasum)
sha() { if command -v sha256sum >/dev/null; then sha256sum "$1" | awk '{print $1}';
        else shasum -a 256 "$1" | awk '{print $1}'; fi; }

label() { case "$1" in
  "$UNMOD") echo "UNMODIFIED (088097eb)";;
  "$STRIP") echo "STRIPPED   (043f2050)";;
  "$UPX")   echo "UPX-PACKED (98c37893)";;
  *)        echo "UNKNOWN / not a figure hash";; esac; }

printf '%-26s %-14s %s\n' IMAGE LANE HASH
printf '%s\n' "--------------------------------------------------------------------------------"

for img in "${IMAGES[@]}"; do
  docker rm -f vtmp >/dev/null 2>&1
  if ! docker create --name vtmp "$img" >/dev/null 2>&1; then
    printf '%-26s %s\n' "$img" "(image not found)"; continue
  fi
  # find the compiled target under /usr/local (exclude base /usr/bin/openssl)
  path=$(docker export vtmp | tar -tf - 2>/dev/null \
         | grep -iE '^usr/local/.*bin/openssl$' | head -1)
  if [ -z "$path" ]; then
    printf '%-26s %s\n' "$img" "(no /usr/local target — shell-free or built elsewhere)"
    docker rm -f vtmp >/dev/null 2>&1; continue
  fi
  docker cp "vtmp:/$path" /tmp/rq3bin >/dev/null 2>&1
  docker rm -f vtmp >/dev/null 2>&1
  h=$(sha /tmp/rq3bin)
  printf '%-26s %-14s %s\n' "$img" "$(label "$h" | awk '{print $1}')" "$h"

  # if it's the UPX target, unpack and confirm it returns to the unmodified hash
  if [ "$h" = "$UPX" ] && command -v upx >/dev/null; then
    upx -d /tmp/rq3bin -o /tmp/rq3bin.un >/dev/null 2>&1
    uh=$(sha /tmp/rq3bin.un)
    if [ "$uh" = "$UNMOD" ]; then
      echo "    -> upx -d = $uh  MATCHES unmodified 088097eb  (same binary confirmed)"
    else
      echo "    -> upx -d = $uh  DOES NOT match 088097eb  (different source binary!)"
    fi
    rm -f /tmp/rq3bin.un
  fi
done
rm -f /tmp/rq3bin