# RQ3 Experiment: Pre-steps and Scan Commands

## Scanning

The detection scan uses the shared base script `scan.sh` (build + Syft + Grype +
Trivy + `docker history`):

```
./scan.sh <test-id> <dockerfile-path> "<grep-pattern>"
```

`scan.sh` builds and tags the image `rq1-<test-id>` and writes results to
`results/<TEST-ID>/`. It does **not** build pre-built tags, so the SlimToolkit
cases (supplied as an image tag) are scanned **manually** — see *Scanning a
pre-built tag*. `scan.sh` also does not run the extended binary forensic checks;
run those manually per *Binary / strip inspection (D4c)*.

Clear the results dir first: `rm -rf results/<TEST-ID>`.

### Scanning a pre-built tag (SlimToolkit)

```bash
mkdir -p results/<TEST-ID>
syft  <tag> -o json  > results/<TEST-ID>/syft.json
grype <tag> -o json  > results/<TEST-ID>/grype.json
trivy image <tag> --format json > results/<TEST-ID>/trivy.json
docker history <tag> --no-trunc > results/<TEST-ID>/docker-history.txt
```

**Build-context inputs.**
- Prebuilt binaries live in `binaries/` (`openssl`, `redis-server`,
  `libssl.so.3`, `libcrypto.so.3`); the `DP`/`DPL` Dockerfiles `COPY binaries/…`.
- `COL` cases read the source tarballs from `sources/`
  (`openssl-3.0.17.tar.gz`, `redis-7.0.15.tar.gz`).
- `SLIM` cases can't be a Dockerfile: build a pre-slim image, run `slim build`,
  then scan the resulting tag as a pre-built tag (above).

---

## Detection suite (10 cases)

| Test | Pre-steps | Scan command |
|------|-----------|--------------|
| SSL-CO-UPX | UPX v4.2.1 ARM64 pulled from GitHub during build — needs internet | `./scan.sh SSL-CO-UPX Detection/Dockerfile.SSL-CO-UPX "openssl\|libssl"` |
| SSL-CO-STRIP | None | `./scan.sh SSL-CO-STRIP Detection/Dockerfile.SSL-CO-STRIP "openssl\|libssl"` |
| RED-CO-UPX | UPX from GitHub | `./scan.sh RED-CO-UPX Detection/Dockerfile.RED-CO-UPX "redis"` |
| RED-CO-STRIP | None | `./scan.sh RED-CO-STRIP Detection/Dockerfile.RED-CO-STRIP "redis"` |
| SSL-DP-UPX | Prebuilt `binaries/openssl` present | `./scan.sh SSL-DP-UPX Detection/Dockerfile.SSL-DP-UPX "openssl\|libssl"` |
| SSL-DP-STRIP | Prebuilt `binaries/openssl` present | `./scan.sh SSL-DP-STRIP Detection/Dockerfile.SSL-DP-STRIP "openssl\|libssl"` |
| RED-DP-UPX | Prebuilt `binaries/redis-server` present | `./scan.sh RED-DP-UPX Detection/Dockerfile.RED-DP-UPX "redis"` |
| RED-DP-STRIP | Prebuilt `binaries/redis-server` present | `./scan.sh RED-DP-STRIP Detection/Dockerfile.RED-DP-STRIP "redis"` |
| FLK-PT-MSB | None | `./scan.sh FLK-PT-MSB Detection/Dockerfile.FLK-PT-MSB "flask\|Flask"` |
| SSL-CO-MSB | None (confirmatory) | `./scan.sh SSL-CO-MSB Detection/Dockerfile.SSL-CO-MSB "openssl\|libssl"` |

---

## Traceability suite — SlimToolkit (6 cases)

Each: build the pre-slim image, run `slim build` (tag `rq3-<id-lowercased>`), then
**scan the resulting tag as a pre-built tag** (see *Scanning a pre-built tag*).

| Test | Pre-steps | Scan (pre-built tag) |
|------|-----------|----------------------|
| SSL-CO-SLIM | `docker build -f Traceability/Dockerfile.SSL-CO-SLIM -t rq3-ssl-co-slim-pre .` <br> `slim build --target rq3-ssl-co-slim-pre --tag rq3-ssl-co-slim --http-probe=false --exec "/usr/local/openssl/bin/openssl version"` | `rq3-ssl-co-slim` |
| RED-CO-SLIM | `docker build -f Traceability/Dockerfile.RED-CO-SLIM -t rq3-red-co-slim-pre .` <br> `slim build --target rq3-red-co-slim-pre --tag rq3-red-co-slim --http-probe=false --exec "/usr/local/bin/redis-server --version"` | `rq3-red-co-slim` |
| SSL-COL-SLIM | `sources/openssl-3.0.17.tar.gz` present · `docker build -f Traceability/Dockerfile.SSL-COL-SLIM -t rq3-ssl-col-slim-pre .` <br> `slim build --target rq3-ssl-col-slim-pre --tag rq3-ssl-col-slim --http-probe=false --exec "/usr/local/openssl/bin/openssl version"` | `rq3-ssl-col-slim` |
| RED-COL-SLIM | `sources/redis-7.0.15.tar.gz` present · `docker build -f Traceability/Dockerfile.RED-COL-SLIM -t rq3-red-col-slim-pre .` <br> `slim build --target rq3-red-col-slim-pre --tag rq3-red-col-slim --http-probe=false --exec "/usr/local/bin/redis-server --version"` | `rq3-red-col-slim` |
| SSL-DP-SLIM | `binaries/openssl`, `binaries/libssl.so.3`, `binaries/libcrypto.so.3` present · `docker build -f Traceability/Dockerfile.SSL-DP-SLIM -t rq3-ssl-dp-slim-pre .` <br> `slim build --target rq3-ssl-dp-slim-pre --tag rq3-ssl-dp-slim --http-probe=false --exec "/usr/local/bin/openssl version"` | `rq3-ssl-dp-slim` |
| RED-DP-SLIM | `binaries/redis-server` present · `docker build -f Traceability/Dockerfile.RED-DP-SLIM -t rq3-red-dp-slim-pre .` <br> `slim build --target rq3-red-dp-slim-pre --tag rq3-red-dp-slim --http-probe=false --exec "/usr/local/bin/redis-server --version"` | `rq3-red-dp-slim` |

---

## Traceability suite — Distroless (7 cases)

Plain builds; distroless has no shell, so inspect via `docker export` (see
*Binary / strip inspection* below) and record direct-execution checks as Not
Assessable.

| Test | Pre-steps | Scan command |
|------|-----------|--------------|
| SSL-CO-DLS | None | `./scan.sh SSL-CO-DLS Traceability/Dockerfile.SSL-CO-DLS "openssl\|libssl"` |
| RED-CO-DLS | None | `./scan.sh RED-CO-DLS Traceability/Dockerfile.RED-CO-DLS "redis"` |
| SSL-COL-DLS | `sources/openssl-3.0.17.tar.gz` present | `./scan.sh SSL-COL-DLS Traceability/Dockerfile.SSL-COL-DLS "openssl\|libssl"` |
| RED-COL-DLS | `sources/redis-7.0.15.tar.gz` present | `./scan.sh RED-COL-DLS Traceability/Dockerfile.RED-COL-DLS "redis"` |
| SSL-DP-DLS | `binaries/openssl` + `binaries/libssl.so.3` + `binaries/libcrypto.so.3` | `./scan.sh SSL-DP-DLS Traceability/Dockerfile.SSL-DP-DLS "openssl\|libssl"` |
| RED-DP-DLS | `binaries/redis-server` | `./scan.sh RED-DP-DLS Traceability/Dockerfile.RED-DP-DLS "redis"` |
| SSL-DPL-DLS | `binaries/openssl` | `./scan.sh SSL-DPL-DLS Traceability/Dockerfile.SSL-DPL-DLS "openssl\|libssl"` |

---

## Composed suite (7 cases)

Compound technique stacks. All compile in-image (`COPY --from=builder`), so no
context binaries are needed. UPX cases pull UPX from GitHub during build.

| Test | Pre-steps | Scan command |
|------|-----------|--------------|
| RED-CO-MSB | None | `./scan.sh RED-CO-MSB Composed/Dockerfile.RED-CO-MSB "redis"` |
| RED-CO-STRIP-DLS | None (distroless) | `./scan.sh RED-CO-STRIP-DLS Composed/Dockerfile.RED-CO-STRIP-DLS "redis"` |
| RED-CO-UPX-DLS | None (distroless; UPX from GitHub) | `./scan.sh RED-CO-UPX-DLS Composed/Dockerfile.RED-CO-UPX-DLS "redis"` |
| SSL-CO-STRIP-DLS | None (distroless) | `./scan.sh SSL-CO-STRIP-DLS Composed/Dockerfile.SSL-CO-STRIP-DLS "openssl\|libssl"` |
| SSL-CO-UPX-DLS | None (distroless; UPX from GitHub) | `./scan.sh SSL-CO-UPX-DLS Composed/Dockerfile.SSL-CO-UPX-DLS "openssl\|libssl"` |
| RED-CO-UPX-SLIM | `docker build -f Composed/Dockerfile.RED-CO-UPX-SLIM -t rq3-red-co-upx-slim-pre .` <br> `slim build --target rq3-red-co-upx-slim-pre --tag rq3-red-co-upx-slim --http-probe=false --exec "/usr/local/bin/redis-server --version"` | scan pre-built tag `rq3-red-co-upx-slim` |
| SSL-CO-UPX-SLIM | `docker build -f Composed/Dockerfile.SSL-CO-UPX-SLIM -t rq3-ssl-co-upx-slim-pre .` <br> `slim build --target rq3-ssl-co-upx-slim-pre --tag rq3-ssl-co-upx-slim --http-probe=false --exec "/usr/local/openssl/bin/openssl version"` | scan pre-built tag `rq3-ssl-co-upx-slim` |

---

## Binary / strip inspection (D4c), run manually

`scan.sh` does not run the extended binary forensic checks. Inspect the compiled
target **host-side** (works for shell-free images too).

**Use the compiled target path, not the base `/usr/bin/openssl`.** OpenSSL is built
with `--prefix=/usr/local/openssl`, so the target is `/usr/local/openssl/bin/openssl`
(redis: `/usr/local/bin/redis-server`). The base image's apt `/usr/bin/openssl`
(3.0.20) is **not** the target and must be ignored.

```bash
docker create --name t <tag>
docker cp t:/usr/local/openssl/bin/openssl /tmp/ossl   # redis: /usr/local/bin/redis-server
docker rm t
sha256sum /tmp/ossl
strings /tmp/ossl | grep -iE 'UPX!|OpenSSL 3'          # version literal / packer signature
greadelf -h /tmp/ossl | grep -i 'section headers'      # e_shoff==0 -> UPX  (brew install binutils)
greadelf -n /tmp/ossl | grep -i 'build id'
greadelf -s /tmp/ossl | grep -c FUNC                   # 0 = stripped
# packed binary: confirm identity by unpacking
upx -d /tmp/ossl -o /tmp/ossl_unpacked && sha256sum /tmp/ossl_unpacked
```

**Verified OpenSSL target values** (compiled 3.0.17, one binary in three states;
`upx -d` of `98c37893` returns `088097eb`, confirming all three lanes are the same binary):

| State | SHA256 (prefix) | Stripped | Version by `strings` | UPX sig. |
|-------|-----------------|----------|----------------------|----------|
| Unmodified (MSB, distroless, SlimToolkit) | `088097eb` | No  | `OpenSSL 3.0.17` | No  |
| Stripped (strip, direct-place, strip+DLS) | `043f2050` | Yes | `OpenSSL 3.0.17` | No  |
| UPX-packed (UPX, UPX+DLS, UPX+SLIM)       | `98c37893` | n/a | none (hidden)    | Yes |

---

## Regenerating the prebuilt binaries (`binaries/`)

The `DP`/`DPL` cases reuse binaries extracted once from a compiled image:

```bash
mkdir -p binaries
docker create --name x rq1-ssl-co-strip
docker cp x:/usr/local/openssl/bin/openssl        binaries/openssl
docker cp x:/usr/local/openssl/lib/libssl.so.3    binaries/libssl.so.3
docker cp x:/usr/local/openssl/lib/libcrypto.so.3 binaries/libcrypto.so.3
docker rm x

docker create --name y rq1-red-co-strip
docker cp y:/usr/local/bin/redis-server binaries/redis-server
docker rm y
```
