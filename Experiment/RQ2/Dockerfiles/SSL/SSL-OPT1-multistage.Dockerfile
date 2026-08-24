# =============================================================
# RQ2 Experiment: openssl
# Test ID: SSL-OPT1
# Practice: Multi-stage build
# Categories: Filesystem content + Image layer structure
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d AS builder

RUN apt-get update && \
    apt-get install -y --no-install-recommends openssl=3.0.17-1~deb12u2 && \
    rm -rf /var/lib/apt/lists/*

FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

COPY --from=builder /usr/bin/openssl /usr/bin/openssl
COPY --from=builder /usr/lib/aarch64-linux-gnu/libssl.so.3 /usr/lib/aarch64-linux-gnu/
COPY --from=builder /usr/lib/aarch64-linux-gnu/libcrypto.so.3 /usr/lib/aarch64-linux-gnu/

RUN ldconfig