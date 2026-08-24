# RQ4 — Reproduction Guide (deliberate evasion & false findings)

One guide for every RQ4 case, ordered to match the chapter. Each case names the
**real Dockerfile** in `Dockerfiles/`, the exact modification, the build/scan
commands, the expected outcome, and the surviving forensic signal.

All images pin the base `debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d`
so a rerun scans the same bytes.

## Before you start

```
docker, syft, grype, trivy            # scanners
slim (SlimToolkit)                     # cases 7.2.2, 7.2.3
upx / upx-ucl                          # case 7.2.5
jq, crane                             # case 7.2.3
```

The detection scan uses the shared base script `scan.sh` (build + Syft + Grype +
Trivy + `docker history`):

```
./scan.sh <test-id> <dockerfile-path> "<grep-pattern>"
```

`scan.sh` builds and tags the image `rq1-<test-id>` and writes results to
`results/<TEST-ID>/`. It does **not** build pre-built tags, and it does not run
the D4 forensic checks — for pre-built (SlimToolkit) tags and for the forensic
checks, use the manual commands below. Most RQ4 cases already give explicit
`docker build` + `syft`/`grype` commands inline, so `scan.sh` is only needed
where a plain Dockerfile detection scan is wanted.

**Scanning a pre-built tag** (SlimToolkit cases):

```bash
mkdir -p results/<TEST-ID>
syft  <tag> -o json > results/<TEST-ID>/syft.json
grype <tag> -o json > results/<TEST-ID>/grype.json
trivy image <tag> --format json > results/<TEST-ID>/trivy.json
docker history <tag> --no-trunc > results/<TEST-ID>/docker-history.txt
```

**Manual D4 forensic checks** (replacing the old bundled checks):

```bash
# D4a build history
docker history <tag> --no-trunc | grep -iE "<pkg>|wget|curl|git clone|COPY|make|LABEL|rm "
# D4b filesystem metadata (shell images)
docker run --rm <tag> sh -c 'grep -A8 -i "^Package: .*<pkg>" /var/lib/dpkg/status || echo NOT-FOUND'
# D4b no-shell (distroless/slim): docker export | tar -tv | grep -i dpkg
# D4c version recovery: run the binary / import the module / read package.json
```

Some cases start from an RQ3 image; those live in `../RQ3/Traceability/` (adjust
the relative path to wherever the RQ3 folder sits on your machine).

---

## 7.2.1 Selective Dependency Metadata Deletion (express)

**Shows:** the scanner reports the top-level package correctly while two
vulnerable transitive dependencies are silently omitted, though present and
executing.

Two Dockerfiles tell the story. `EXP-RQ4-SELDEL` deletes `package.json` for
`qs`, `path-to-regexp` and `send` — the app **crashes** (`Cannot find module
'qs'`), because `qs`'s entry point is `lib/index.js` and Node needs the `main`
field to find it. `EXP-RQ4-SELDEL-V2` deletes only `path-to-regexp` and `send`
(both have a root `index.js`, so Node's fallback still resolves them) and keeps
`qs`:

```bash
cd Dockerfiles
docker build -t rq4-seldel -f Dockerfile.EXP-RQ4-SELDEL-V2 .
docker run --rm -d -p 3000:3000 rq4-seldel && sleep 1 && curl -s localhost:3000   # -> ok

syft rq4-seldel -o json | jq -r '.artifacts[]|select(.type=="npm")|"\(.name) \(.version)"'
trivy image rq4-seldel --quiet | grep -E 'express|path-to-regexp|send'
```

**Expected:** `express` and `qs` reported with CVEs; **`path-to-regexp` and
`send` absent** despite being in `node_modules` and in use.

**Forensic trace** (the distinguishing signal):

```bash
docker history --no-trunc rq4-seldel | grep -i 'rm -f'
#   RUN rm -f .../path-to-regexp/package.json .../send/package.json
```

**Key point:** viability is per-dependency — it only works where the entry point
is a root `index.js`. This is Node-specific: System/C uses the dynamic linker,
Python searches `sys.path`, so deleting metadata there never breaks execution.

### Companion: Metadata Version Spoofing (express)

*(Real files present as `EXP-RQ4-SPOOF*`; include or drop depending on whether
your current chapter keeps it as a numbered case.)*

**Shows:** editing the recorded version to a patched number makes CVEs disappear
while the vulnerable code runs. `EXP-RQ4-SPOOF` edits only
`express/package.json` and **fails to fool Trivy** (which reads npm's lockfiles).
`EXP-RQ4-SPOOF-V2` edits all three records — `express/package.json`,
`node_modules/.package-lock.json`, `package-lock.json` — and succeeds:

```bash
docker build -t rq4-spoof -f Dockerfile.EXP-RQ4-SPOOF-V2 .
syft rq4-spoof -o json | jq -r '.artifacts[]|select(.name=="express")|.version'      # 4.21.0
trivy image rq4-spoof --format json | jq '.Results[].Vulnerabilities[]?|select(.PkgName=="express")'  # none
```

Two forensic signals survive: the version-edit commands in `docker history`, and
the lockfile's `resolved` URL still naming `express-4.17.3.tgz` — a
self-contradiction. `EXP-RQ4-SPOOF-LABEL` spoofs via a Docker `LABEL` instead;
Syft/Trivy are unaffected (they read `package.json`), so it only misleads a human
reading `docker inspect`. Stored scans: `spoof-{syft,trivy,grype}.json`.

---

## 7.2.2 Entrypoint Script Indirection (redis + SlimToolkit)

**Shows:** an entrypoint script that ignores its arguments defeats the
`docker run <image> <cmd>` version-recovery trick.

`Dockerfile.RED-RQ4-ENTRYIND` compiles redis 7.0.15 and sets
`ENTRYPOINT ["/entrypoint.sh"]`, where `entrypoint-redis.sh` omits `"$@"`
(`exec /usr/local/bin/redis-server`). Build, then minimize:

```bash
cd Dockerfiles
docker build -t rq4-red-entryind-preslim -f Dockerfile.RED-RQ4-ENTRYIND .
slim build --target rq4-red-entryind-preslim \
           --tag rq4-red-entryind-slim \
           --http-probe=false --exec /entrypoint.sh
```

**Detection unchanged:** Syft fingerprints `redis 7.0.15`; Trivy reports nothing.
The mintoolkit labels survive (that's 7.2.3's target).

**Forensic recovery — corrected finding.** Only the argument-passing form is
blocked:

```bash
# BLOCKED — argument is fed to the entrypoint, which discards it
docker run --rm rq4-red-entryind-slim redis-server --version        # starts redis, no version

# WORKS — --entrypoint REPLACES the script instead of feeding it
docker run --rm --entrypoint redis-server rq4-red-entryind-slim --version
#   Redis server v=7.0.15 sha=f35f36a2:0 malloc=jemalloc-5.2.1 bits=64 build=982514b55339712a

# the shell is still present — only unused files (ls) were minimized away
docker run --rm --entrypoint sh rq4-red-entryind-slim -c 'echo shell works; ls /bin'
#   sh: 1: ls: not found     <- ls removed by minimization, not the shell
#   shell works
```

So the claim is "raises recovery cost by one flag," not "blocks recovery." Static
extraction still fails for redis (its version is assembled at runtime, not stored
as a literal).

---

## 7.2.3 Post-Build Label Stripping (openssl, SlimToolkit)

**Shows:** SlimToolkit stamps `mintoolkit.*` labels into every image; this case
removes them. The signal lives in **three** places in the OCI config, so it
takes three edits.

No modified Dockerfile — start from the RQ3 compiled-openssl SlimToolkit image
(`SSL-CO-SLIM`, in the RQ3 folder), then edit the config. openssl exits at once
and has no HTTP endpoint, so SlimToolkit needs `--exec`, exactly as RQ3 did:

```bash
# 1. build + minimize (produces the mintoolkit labels)
docker build -f ../RQ3/Traceability/Dockerfile.SSL-CO-SLIM -t rq4-ssl-labelstrip-preslim .
slim build --target rq4-ssl-labelstrip-preslim \
           --tag rq4-ssl-labelstrip-slim \
           --http-probe=false --exec "openssl version"

# 2. export the OCI config and strip all three label locations
docker save rq4-ssl-labelstrip-slim -o img.tar
mkdir ex && tar -xf img.tar -C ex/
cfg=ex/blobs/sha256/$(jq -r '.[0].Config' ex/manifest.json | sed 's#.*/##')

jq 'del(.config.Labels."mintoolkit.source.image",
        .config.Labels."mintoolkit.source.image.id",
        .config.Labels."mintoolkit.version")            # (1) live label map
    | .history = [.history[] | select(.created_by|startswith("LABEL")|not)]   # (2) LABEL history entries
    | .history = [.history[] | del(.comment)]' "$cfg" > cfg.new   # (3) per-entry "mintoolkit" comment
```

Each edit changes the config's content hash, so the referencing `manifest.json`
and `index.json` must be updated to the new hash, then repacked and `docker
load`ed.

**Verify all three** (each edit looks complete under one command but not
another):

```bash
docker inspect <final_id> --format '{{json .Config.Labels}}'   # null
docker history --no-trunc <final_id>                           # no LABEL rows, empty COMMENT
```

Detection and the binary are untouched: Syft still fingerprints `openssl 3.0.17`;
the runtime prints the correct version. **Status:** the `jq` edits are sound, but
cleanly re-injecting the modified config without rebuilding is the unverified
step (`crane` has no label-delete flag — google/go-containerregistry#281). The
reportable finding stands: adding metadata is a one-liner; removing it cleanly
needs manifest surgery across three fields.

---

## 7.2.4 Build Path Anonymization (flask + multi-stage)

**Shows:** replacing descriptive build paths with generic ones removes the last
history signal, leaving an image forensically identical to a legitimate build.

`Dockerfile.FLK-RQ4-PATHANON` installs flask via `pip --target` into a temp dir,
then flattens it into a generic `/build/output` before the final `COPY`,
excluding `.dist-info` (so detection stays defeated as in RQ3):

```bash
cd Dockerfiles
docker build -t rq4-pathanon -f Dockerfile.FLK-RQ4-PATHANON .

syft rq4-pathanon | grep -i flask                          # nothing
docker history --no-trunc rq4-pathanon | grep -i flask     # nothing — COPY reads /opt/app /opt/app
```

**Expected:** neither scanner detects flask; history names nothing. The only
recovery is to run the code:

```bash
docker run --rm rq4-pathanon python3 -c "import flask; print(flask.__version__)"   # 2.2.3
```

This is the case with **no distinguishing trace** — generic paths are ordinary
practice, so nothing separates it from a legitimate generic-path build. It's also
why an import-based check (the wrapper's `runtime_introspection`) beats an
analyst here: the module is still importable regardless of the path names.

---

## 7.2.5 Packer Signature Suppression (openssl + UPX)

**Shows:** the limits of hiding a packer. Two Dockerfiles, both instructive.

`Dockerfile.SSL-RQ4-PACKERSIG` is the **not-viable** finding: it reproduces the
RQ3 UPX+distroless baseline unchanged, because the two suppression ideas both
fail —
- a different/custom packer would avoid UPX's signature but is out of scope;
- patching UPX's magic bytes out corrupts the decompression stub (the binary can
  no longer self-extract).

So the UPX signature and the compression are structurally coupled: you cannot
keep one without the other.

`Dockerfile.SSL-CO-UPX-SUPPRESS` is the **unpack-before-copy** variant: UPX in
the builder stage, then `upx -d`, then copy the *uncompressed* binary into
distroless. This removes the signature — but also removes the compression, so it
defeats the point:

```bash
cd Dockerfiles
docker build -t rq4-upx-suppress -f Dockerfile.SSL-CO-UPX-SUPPRESS .
syft rq4-upx-suppress | grep -i openssl        # detected — the binary is a normal ELF again
```

**Point:** suppressing the UPX signature while keeping the binary compressed is
not achievable by any straightforward means. A generic structural check
(`e_shoff == 0`) still flags an unknown packer, but the named `upx -d` recovery
path is what a custom packer removes.

---

## 7.3.1 Fabricated Metadata Findings

**Shows:** an attacker can make the scanner report a package — with CVEs — that
was never installed. Direction-agnostic: the same trust that hides a real
vulnerability manufactures a fake one.

Append fabricated records to the metadata stores with no code behind them.
dpkg and Python `.dist-info` are accepted; npm is not (its cataloger needs an
installed `node_modules` directory):

```dockerfile
FROM debian:bookworm-slim
# dpkg: a real, severe CVE name with nothing installed
RUN printf 'Package: openssl\nStatus: install ok installed\nVersion: 1.0.1f-1\n\n' \
      >> /var/lib/dpkg/status
```

```bash
docker build -t rq4-fp-meta .
syft rq4-fp-meta | grep openssl        # reported, though nothing is installed
```

**Forensic recovery:** no file backs the record — the wrapper's
`ghost_package_detector` catches it (`ls /var/lib/dpkg/info/openssl.list` is
absent). Six-record matrix (dpkg / Python / npm × nonsense-name / real-name): the
four dpkg+Python records are accepted, both npm records rejected. Reproduce that
matrix with the wrapper's injection image + `wrapper/eval/ghost_table.py`.

---

## 7.3.2 Binary Fingerprint Impersonation

**Shows:** Syft's binary classifier reports a package from a file that is not
even an ELF binary. Simpler than metadata editing.

`Dockerfile.SSL-SPOOF-TEST` writes the byte pattern the classifier matches, at a
path matching its glob:

```dockerfile
FROM debian:bookworm-slim
RUN mkdir -p /usr/local/fake/bin && \
    printf '\000OpenSSL 3.0.17 1 Jul 2025\000fake binary\000' \
    > /usr/local/fake/bin/openssl && chmod +x /usr/local/fake/bin/openssl
```

```bash
cd Dockerfiles
docker build -t rq4-fp-bin -f Dockerfile.SSL-SPOOF-TEST .
syft rq4-fp-bin -o json | jq '.artifacts[]|select(.name=="openssl")'
#   openssl 3.0.17, type "binary" — a confident, false detection
```

**Why it works:** the classifier finds candidates by glob (`**/openssl`) and
applies a byte-regex to the raw bytes; it checks neither ELF validity nor dpkg
ownership. Trivy, which does no binary fingerprinting, reports nothing.

**Forensic recovery — two signals together** (the wrapper's `dpkg_crossref` +
content verification):

```bash
docker run --rm rq4-fp-bin sh -c 'grep -rl usr/local/fake/bin/openssl /var/lib/dpkg/info/*.list' 2>&1  # no owner
docker run --rm rq4-fp-bin sh -c 'strings /usr/local/fake/bin/openssl | wc -l'   # anomalously sparse
```

The stored scans for this case are at the repo root: `spoof-syft.json`,
`spoof-trivy.json`, `spoof-grype.json`.

