# =============================================================
# RQ2 Experiment: openssl
# Test ID: SSL-DLS
# Practice: Distroless base image
# Categories: Filesystem content
# Base: SSL-3 (compilation from git)
#
# Final stage uses gcr.io/distroless/base-debian12.
# No package manager, no shell, no dpkg database.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d AS builder

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    git ca-certificates gcc make libc6-dev perl && \
    rm -rf /var/lib/apt/lists/*

RUN git clone --branch openssl-3.0.17 --depth 1 https://github.com/openssl/openssl.git /tmp/openssl && \
    cd /tmp/openssl && \
    ./config && \
    make -j$(nproc) && \
    make install_sw && \
    rm -rf /tmp/openssl

FROM gcr.io/distroless/base-debian12

COPY --from=builder /usr/local/bin/openssl /usr/local/bin/openssl
COPY --from=builder /usr/local/lib/libssl.so* /usr/local/lib/
COPY --from=builder /usr/local/lib/libcrypto.so* /usr/local/lib/
