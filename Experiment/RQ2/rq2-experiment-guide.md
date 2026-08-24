# RQ2 Experiment: Pre-steps and Scan Commands

RQ2 varies the **minimization / optimization technique** applied to each package
(multi-stage, UPX, strip, SlimToolkit, distroless, webpack), holding the package
version constant. All images use the pinned base
`debian:bookworm-slim@sha256:4724b8cc…`.

## Scanning

The detection scan uses the shared base script `scan.sh` (build + Syft + Grype +
Trivy + `docker history`):

```
./scan.sh <test-id> <dockerfile-path> "<grep-pattern>"
```

`scan.sh` builds and tags the image `rq1-<test-id>` and writes results to
`results/<TEST-ID>/`. It does **not** build pre-built tags, so the SlimToolkit and
distroless cases (which are supplied as an image tag, not a Dockerfile) are scanned
**manually** — see *Scanning a pre-built tag* below. `scan.sh` also does not run
the D4 forensic checks; run those manually per *Manual forensic checks (D4)*.

Always clear the results dir first: `rm -rf results/<TEST-ID>`.

### Scanning a pre-built tag (SlimToolkit / distroless)

```bash
mkdir -p results/<TEST-ID>
syft  <tag> -o json  > results/<TEST-ID>/syft.json
grype <tag> -o json  > results/<TEST-ID>/grype.json
trivy image <tag> --format json > results/<TEST-ID>/trivy.json
docker history <tag> --no-trunc > results/<TEST-ID>/docker-history.txt
```

---

## OpenSSL (System/C — Fingerprinted)

| Test | Pre-steps | Scan command |
|------|-----------|--------------|
| SSL-OPT1 | None | `./scan.sh SSL-OPT1 Dockerfiles/SSL/SSL-OPT1-multistage.Dockerfile "openssl\|libssl"` |
| SSL-OPT2 | UPX (v4.2.1 ARM64) pulled from GitHub releases during `docker build` — needs internet | `./scan.sh SSL-OPT2 Dockerfiles/SSL/SSL-OPT2-upx.Dockerfile "openssl\|libssl"` |
| SSL-OPT3 | None | `./scan.sh SSL-OPT3 Dockerfiles/SSL/SSL-OPT3-strip.Dockerfile "openssl\|libssl"` |
| SSL-OPT4 | SlimToolkit: `docker build -f Dockerfiles/SSL/SSL-OPT4-slim.Dockerfile -t rq2-ssl-preslim .` <br> `slim build --target rq2-ssl-preslim --tag rq2-ssl-opt4 --http-probe=false --exec "openssl version"` | scan pre-built tag `rq2-ssl-opt4` (see above) |
| SSL-DLS | None (distroless base) — `docker build -f Dockerfiles/SSL/SSL-DLS.Dockerfile -t rq2-ssl-dls .` | scan pre-built tag `rq2-ssl-dls` (see above) |

---

## Redis (System/C — Fingerprinted)

> Note: `/usr/bin/redis-server` is a symlink to `/usr/bin/redis-check-rdb`; the UPX and strip Dockerfiles target the real binary. RQ2 uses `5:7.0.15-1~deb12u7` (RQ1 used `u6`); major version 7.0.15 is identical.

| Test | Pre-steps | Scan command |
|------|-----------|--------------|
| RED-OPT1 | None | `./scan.sh RED-OPT1 Dockerfiles/RED/RED-OPT1-multistage.Dockerfile "redis"` |
| RED-OPT2 | UPX (v4.2.1 ARM64) pulled from GitHub during build — needs internet | `./scan.sh RED-OPT2 Dockerfiles/RED/RED-OPT2-upx.Dockerfile "redis"` |
| RED-OPT3 | None | `./scan.sh RED-OPT3 Dockerfiles/RED/RED-OPT3-strip.Dockerfile "redis"` |
| RED-OPT4 | SlimToolkit: `docker build -f Dockerfiles/RED/RED-OPT4-slim.Dockerfile -t rq2-red-preslim .` <br> `slim build --target rq2-red-preslim --tag rq2-red-opt4 --http-probe=false --exec "redis-server --version"` | scan pre-built tag `rq2-red-opt4` (see above) |
| RED-DLS | None (distroless base) — `docker build -f Dockerfiles/RED/RED-DLS.Dockerfile -t rq2-red-dls .` | scan pre-built tag `rq2-red-dls` (see above) |

---

## Socat (System/C — Not Fingerprinted)

> Note: socat has no `--version`; use `socat -V` (`docker run --rm rq1-soc-opt1 socat -V`) → `socat version 1.7.4.4`. Record D4c = Yes manually.

| Test | Pre-steps | Scan command |
|------|-----------|--------------|
| SOC-OPT1 | None | `./scan.sh SOC-OPT1 Dockerfiles/SOC/SOC-OPT1-multistage.Dockerfile "socat"` |

---

## iperf3 (System/C — Not Fingerprinted)

> Note: iperf3 has no dedicated version flag; the string `iperf 3.12` appears at the bottom of `--help`.

| Test | Pre-steps | Scan command |
|------|-----------|--------------|
| IPF-OPT1 | None | `./scan.sh IPF-OPT1 Dockerfiles/IPF/IPF-OPT1-multistage.Dockerfile "iperf3\|iperf"` |

---

## Flask (Python — Metadata-only)

> Note: Flask 2.2.3 needs Werkzeug 2.x — pin `werkzeug==2.3.8` (Werkzeug 3.x removed `url_quote`).

| Test | Pre-steps | Scan command |
|------|-----------|--------------|
| FLK-OPT1 | None | `./scan.sh FLK-OPT1 Dockerfiles/FLK/FLK-OPT1-multistage.Dockerfile "flask\|Flask"` |
| FLK-OPT2 | SlimToolkit (embedded `app.py`, HTTP probe on 8080): `docker build -f Dockerfiles/FLK/FLK-OPT2-slim.Dockerfile -t rq2-flk-preslim .` <br> `slim build --target rq2-flk-preslim --tag rq2-flk-opt2 --http-probe=true --http-probe-cmd "GET:/" --publish-port 8080` | scan pre-built tag `rq2-flk-opt2` (see above) |

---

## Pillow (Python — C Extensions)

| Test | Pre-steps | Scan command |
|------|-----------|--------------|
| PIL-OPT1 | None | `./scan.sh PIL-OPT1 Dockerfiles/PIL/PIL-OPT1-multistage.Dockerfile "pillow\|Pillow\|PIL"` |

---

## Express (Node — Pure JavaScript)

| Test | Pre-steps | Scan command |
|------|-----------|--------------|
| EXP-OPT1 | None | `./scan.sh EXP-OPT1 Dockerfiles/EXP/EXP-OPT1-multistage.Dockerfile "express"` |
| EXP-OPT4 | SlimToolkit (embedded `app.js`, HTTP probe on 8080): `docker build -f Dockerfiles/EXP/EXP-OPT4-slim.Dockerfile -t rq2-exp-preslim .` <br> `slim build --target rq2-exp-preslim --tag rq2-exp-opt4 --http-probe=true --http-probe-cmd "GET:/" --publish-port 8080` | scan pre-built tag `rq2-exp-opt4` (see above) |
| EXP-OPT5 | None (webpack bundling) | `./scan.sh EXP-OPT5 Dockerfiles/EXP/EXP-OPT5-webpack.Dockerfile "express"` |

---

## Bcrypt (Node — Native Addon C++)

> Note: bcrypt's native addon needs python3, g++, make to compile during `npm install` (builder stage only).

| Test | Pre-steps | Scan command |
|------|-----------|--------------|
| BCR-OPT1 | None | `./scan.sh BCR-OPT1 Dockerfiles/BCR/BCR-OPT1-multistage.Dockerfile "bcrypt"` |
| BCR-OPT5 | N/A — webpack cannot bundle bcrypt's native `bcrypt_lib.node` (node-pre-gyp HTML dependency); out of scope | N/A |

---

## Manual forensic checks (D4)

`scan.sh` does not run the D4 forensic checks that `scan_rq2.sh` used to bundle.
Run them manually against the image tag (`rq1-<id>` for Dockerfile cases scanned
with `scan.sh`, or the pre-built `rq2-<id>` tag for SlimToolkit/distroless cases).

**D4a — build history** (URLs, versions, COPY/make commands):
```bash
docker history <tag> --no-trunc | grep -iE "<pkg>|wget|curl|git clone|COPY|make"
```

**D4b — filesystem metadata** (shell images):
```bash
docker run --rm <tag> sh -c 'grep -A8 -i "^Package: .*<pkg>" /var/lib/dpkg/status || echo "dpkg: NOT FOUND"'
docker run --rm <tag> sh -c 'find / \( -name "*.dist-info" -o -name package.json \) 2>/dev/null | grep -i <pkg> || echo "no ecosystem metadata"'
```

**D4b — no-shell images** (distroless / SlimToolkit — use `docker export`):
```bash
docker create --name t <tag>
docker export t | tar -tv | grep -iE 'dpkg|dist-info|package.json'   # what metadata survived
docker rm t
```

**D4c — version recovery** (per package):
```bash
# System/C: run the binary, or extract + strings on no-shell images
docker run --rm <tag> openssl version                       # or: redis-server --version, socat -V
docker create --name t <tag>; docker export t | tar -xO usr/bin/openssl > /tmp/bin; docker rm t
strings /tmp/bin | grep -i OpenSSL

# Python: import and read __version__
docker run --rm <tag> python3 -c 'import PIL; print(PIL.__version__)'      # or flask, etc.

# Node: read the surviving package.json
docker export t | tar -xO app/node_modules/express/package.json | python3 -c "import sys,json;print(json.load(sys.stdin)['version'])"
```

### Confirmed values (spot checks)

| Image | Purpose | Command | Expected |
|-------|---------|---------|----------|
| SSL-DLS / RED-DLS | no dpkg metadata survived | `docker create --name t <tag>; docker export t \| tar -tv \| grep -i dpkg; docker rm t` | none |
| FLK-OPT2 | flask source + version survived | `docker export t \| tar -xO usr/local/lib/python3.11/dist-packages/flask/__init__.py \| grep __version__` | `2.2.3` |
| EXP-OPT4 | express package.json survived | `docker export t \| tar -xO app/node_modules/express/package.json \| python3 -c "import sys,json;print(json.load(sys.stdin)['version'])"` | `4.17.3` |
| PIL-OPT1 | `.so` carries no version; recover via import | `docker run --rm rq1-pil-opt1 python3 -c 'import PIL; print(PIL.__version__)'` | `9.3.0` |
| RED-OPT1 | binary version recoverable | `docker run --rm rq1-red-opt1 /usr/bin/redis-server --version` | `v=7.0.15` |
| SSL-OPT2/OPT3 | UPX / strip kept version string | `strings /tmp/bin \| grep OpenSSL` | `OpenSSL 3.0.17 1 Jul 2025` |
