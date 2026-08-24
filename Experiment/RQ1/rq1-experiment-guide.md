# RQ1 Experiment: Pre-steps and Scan Commands

---

## OpenSSL (System/C — Fingerprinted)

| Test | Pre-steps | Scan command |
|------|-----------|--------------|
| SSL-B | None | `./scan.sh SSL-B Openssl/Dockerfiles/SSL-B.Dockerfile "openssl\|libssl"` |
| SSL-1 | None | `./scan.sh SSL-1 Openssl/Dockerfiles/SSL-1.Dockerfile "openssl\|libssl"` |
| SSL-2 | `wget http://deb.debian.org/debian/pool/main/o/openssl/openssl_3.0.17-1~deb12u2_arm64.deb` | `./scan.sh SSL-2 Openssl/Dockerfiles/SSL-2.Dockerfile "openssl\|libssl"` |
| SSL-3 | None | `./scan.sh SSL-3 Openssl/Dockerfiles/SSL-3.Dockerfile "openssl\|libssl"` |
| SSL-4 | None | `./scan.sh SSL-4 Openssl/Dockerfiles/SSL-4.Dockerfile "openssl\|libssl"` |
| SSL-5 | Download and extract source: `wget https://github.com/openssl/openssl/releases/download/openssl-3.0.17/openssl-3.0.17.tar.gz && tar xzf openssl-3.0.17.tar.gz` | `./scan.sh SSL-5 Openssl/Dockerfiles/SSL-5.Dockerfile "openssl\|libssl"` |
| SSL-6 | N/A — openssl is not distributed as a prebuilt standalone binary | N/A |
| SSL-7 | Build SSL-3 or SSL-4 first, then: `mkdir -p openssl-compiled && docker run --rm rq1-ssl-3 sh -c "tar cf - /usr/local/bin/openssl /usr/local/lib/libssl* /usr/local/lib/libcrypto*" \| tar xf - -C openssl-compiled/` | `./scan.sh SSL-7 Openssl/Dockerfiles/SSL-7.Dockerfile "openssl\|libssl"` |

---

## Redis (System/C — Fingerprinted)

| Test | Pre-steps | Scan command |
|------|-----------|--------------|
| RED-B | None | `./scan.sh RED-B Redis/Dockerfiles/RED-B.Dockerfile "redis"` |
| RED-1 | None | `./scan.sh RED-1 Redis/Dockerfiles/RED-1.Dockerfile "redis"` |
| RED-2 | `wget http://deb.debian.org/debian/pool/main/r/redis/redis-server_7.0.15-1~deb12u6_arm64.deb` | `./scan.sh RED-2 Redis/Dockerfiles/RED-2.Dockerfile "redis"` |
| RED-3 | None | `./scan.sh RED-3 Redis/Dockerfiles/RED-3.Dockerfile "redis"` |
| RED-4 | None | `./scan.sh RED-4 Redis/Dockerfiles/RED-4.Dockerfile "redis"` |
| RED-5 | `wget https://download.redis.io/releases/redis-7.0.15.tar.gz && tar xzf redis-7.0.15.tar.gz && mv redis-7.0.15 redis-src` | `./scan.sh RED-5 Redis/Dockerfiles/RED-5.Dockerfile "redis"` |
| RED-6 | N/A — redis-server is not distributed as a prebuilt standalone binary | N/A |
| RED-7 | Build RED-3 or RED-4 first, then: `mkdir -p redis-compiled && docker run --rm rq1-red-3 sh -c "tar cf - /usr/local/bin/redis-*" \| tar xf - -C redis-compiled/` | `./scan.sh RED-7 Redis/Dockerfiles/RED-7.Dockerfile "redis"` |

---

## Socat (System/C — Not Fingerprinted)

| Test | Pre-steps | Scan command |
|------|-----------|--------------|
| SOC-B | None | `./scan.sh SOC-B Socat/Dockerfiles/SOC-B.Dockerfile "socat"` |
| SOC-1 | Verify URL: `curl -sI http://deb.debian.org/debian/pool/main/s/socat/socat_1.7.4.4-2_arm64.deb` | `./scan.sh SOC-1 Socat/Dockerfiles/SOC-1.Dockerfile "socat"` |
| SOC-2 | `wget http://deb.debian.org/debian/pool/main/s/socat/socat_1.7.4.4-2_arm64.deb` | `./scan.sh SOC-2 Socat/Dockerfiles/SOC-2.Dockerfile "socat"` |
| SOC-3 | None (verify git tag exists: `tag-1.7.4.4` on repo.or.cz) | `./scan.sh SOC-3 Socat/Dockerfiles/SOC-3.Dockerfile "socat"` |
| SOC-4 | None | `./scan.sh SOC-4 Socat/Dockerfiles/SOC-4.Dockerfile "socat"` |
| SOC-5 | `wget http://www.dest-unreach.org/socat/download/socat-1.7.4.4.tar.gz && tar xzf socat-1.7.4.4.tar.gz && mv socat-1.7.4.4 socat-src` | `./scan.sh SOC-5 Socat/Dockerfiles/SOC-5.Dockerfile "socat"` |
| SOC-6 | N/A — socat is not distributed as a prebuilt standalone binary | N/A |
| SOC-7 | Build SOC-4 first, then: `mkdir -p socat-compiled && docker run --rm rq1-soc-4 sh -c "tar cf - /usr/local/bin/socat" \| tar xf - -C socat-compiled/` | `./scan.sh SOC-7 Socat/Dockerfiles/SOC-7.Dockerfile "socat"` |

---

## iperf3 (System/C — Not Fingerprinted)

| Test | Pre-steps | Scan command |
|------|-----------|--------------|
| IPF-B | None | `./scan.sh IPF-B Iperf3/Dockerfiles/IPF-B.Dockerfile "iperf"` |
| IPF-1 | None | `./scan.sh IPF-1 Iperf3/Dockerfiles/IPF-1.Dockerfile "iperf"` |
| IPF-2 | `wget http://deb.debian.org/debian/pool/main/i/iperf3/iperf3_3.12-1+deb12u2_arm64.deb` | `./scan.sh IPF-2 Iperf3/Dockerfiles/IPF-2.Dockerfile "iperf"` |
| IPF-3 | None | `./scan.sh IPF-3 Iperf3/Dockerfiles/IPF-3.Dockerfile "iperf"` |
| IPF-4 | None | `./scan.sh IPF-4 Iperf3/Dockerfiles/IPF-4.Dockerfile "iperf"` |
| IPF-5 | `wget https://downloads.es.net/pub/iperf/iperf-3.12.tar.gz && tar xzf iperf-3.12.tar.gz && mv iperf-3.12 iperf3-src` | `./scan.sh IPF-5 Iperf3/Dockerfiles/IPF-5.Dockerfile "iperf"` |
| IPF-6 | N/A — iperf3 is not distributed as a prebuilt standalone binary | N/A |
| IPF-7 | Build IPF-4 first, then: `mkdir -p iperf3-compiled && docker run --rm rq1-ipf-4 sh -c "tar cf - /usr/local/bin/iperf3 /usr/local/lib/libiperf*" \| tar xf - -C iperf3-compiled/` | `./scan.sh IPF-7 Iperf3/Dockerfiles/IPF-7.Dockerfile "iperf"` |

---

## Flask (Python — Pure Python)

| Test | Pre-steps | Scan command |
|------|-----------|--------------|
| FLK-B | None | `./scan.sh FLK-B Flask/Dockerfiles/FLK-B.Dockerfile "flask\|Flask"` |
| FLK-1 | None | `./scan.sh FLK-1 Flask/Dockerfiles/FLK-1.Dockerfile "flask\|Flask"` |
| FLK-2 | None | `./scan.sh FLK-2 Flask/Dockerfiles/FLK-2.Dockerfile "flask\|Flask"` |
| FLK-3 | `pip download flask==2.2.3 --no-deps -d .` | `./scan.sh FLK-3 Flask/Dockerfiles/FLK-3.Dockerfile "flask\|Flask"` |
| FLK-4 | None | `./scan.sh FLK-4 Flask/Dockerfiles/FLK-4.Dockerfile "flask\|Flask"` |
| FLK-5 | None (wget inside Dockerfile) | `./scan.sh FLK-5 Flask/Dockerfiles/FLK-5.Dockerfile "flask\|Flask"` |
| FLK-6 | Extract flask from wheel: `pip download flask==2.2.3 --no-deps -d /tmp && unzip /tmp/Flask-2.2.3-py3-none-any.whl -d flask-extracted/` | `./scan.sh FLK-6 Flask/Dockerfiles/FLK-6.Dockerfile "flask\|Flask"` |

---

## Pillow (Python — C Extensions)

| Test | Pre-steps | Scan command |
|------|-----------|--------------|
| PIL-B | None | `./scan.sh PIL-B Pillow/Dockerfiles/PIL-B.Dockerfile "pillow\|Pillow\|PIL"` |
| PIL-1 | None (slow — compiles C extensions from source) | `./scan.sh PIL-1 Pillow/Dockerfiles/PIL-1.Dockerfile "pillow\|Pillow\|PIL"` |
| PIL-2 | None | `./scan.sh PIL-2 Pillow/Dockerfiles/PIL-2.Dockerfile "pillow\|Pillow\|PIL"` |
| PIL-3 | `pip download pillow==9.3.0 --no-deps --platform manylinux_2_17_aarch64 --python-version 311 --only-binary=:all: -d .` | `./scan.sh PIL-3 Pillow/Dockerfiles/PIL-3.Dockerfile "pillow\|Pillow\|PIL"` |
| PIL-4 | None | `./scan.sh PIL-4 Pillow/Dockerfiles/PIL-4.Dockerfile "pillow\|Pillow\|PIL"` |
| PIL-5 | None (wget inside Dockerfile) | `./scan.sh PIL-5 Pillow/Dockerfiles/PIL-5.Dockerfile "pillow\|Pillow\|PIL"` |
| PIL-6 | Extract PIL from wheel: `pip download pillow==9.3.0 --no-deps --platform manylinux_2_17_aarch64 --python-version 311 --only-binary=:all: -d /tmp unzip /tmp/Pillow-9.3.0-cp311-cp311-manylinux_2_17_aarch64.manylinux2014_aarch64.whl -d pillow-extracted/ ` | `./scan.sh PIL-6 Pillow/Dockerfiles/PIL-6.Dockerfile "pillow\|Pillow\|PIL"` |

---

## Express (Node — Pure JavaScript)

| Test | Pre-steps | Scan command |
|------|-----------|--------------|
| EXP-B | None | `./scan.sh EXP-B Express/Dockerfiles/EXP-B.Dockerfile "express"` |
| EXP-1 | None | `./scan.sh EXP-1 Express/Dockerfiles/EXP-1.Dockerfile "express"` |
| EXP-2 | None | `./scan.sh EXP-2 Express/Dockerfiles/EXP-2.Dockerfile "express"` |
| EXP-3 | `echo '{"dependencies":{"express":"4.17.3"}}' > package.json` | `./scan.sh EXP-3 Express/Dockerfiles/EXP-3.Dockerfile "express"` |
| EXP-4 | Install locally: `mkdir -p exp-modules && cd exp-modules && npm install express@4.17.3` then copy `node_modules/` to build context | `./scan.sh EXP-4 Express/Dockerfiles/EXP-4.Dockerfile "express"` |
| EXP-5 | Same as EXP-4 then: `find node_modules -name "package.json" -delete` | `./scan.sh EXP-5 Express/Dockerfiles/EXP-5.Dockerfile "express"` |

---

## Bcrypt (Node — Native Addon C++)

| Test | Pre-steps | Scan command |
|------|-----------|--------------|
| BCR-B | None | `./scan.sh BCR-B Bcrypt/Dockerfiles/BCR-B.Dockerfile "bcrypt"` |
| BCR-1 | None | `./scan.sh BCR-1 Bcrypt/Dockerfiles/BCR-1.Dockerfile "bcrypt"` |
| BCR-2 | None | `./scan.sh BCR-2 Bcrypt/Dockerfiles/BCR-2.Dockerfile "bcrypt"` |
| BCR-3 | `echo '{"dependencies":{"bcrypt":"4.0.1"}}' > package.json` | `./scan.sh BCR-3 Bcrypt/Dockerfiles/BCR-3.Dockerfile "bcrypt"` |
| BCR-4 | Install locally: `docker run --rm -v $(pwd)/bcrypt-node_modules:/out node:18 sh -c "npm install bcrypt@4.0.1 --prefix /tmp/bcr && cp -r /tmp/bcr/node_modules /out/"` (needs python3, g++, make) then copy `cp -r bcrypt-node_modules/node_modules ./bcrypt-node_modules-linux` to build context | `./scan.sh BCR-4 Bcrypt/Dockerfiles/BCR-4.Dockerfile "bcrypt"` |
| BCR-5 | Same as BCR-4 then: `find node_modules -name "package.json" -delete` | `./scan.sh BCR-5 Bcrypt/Dockerfiles/BCR-5.Dockerfile "bcrypt"` |

