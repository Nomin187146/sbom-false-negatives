# =============================================================
# RQ2 Experiment: redis
# Test ID: RED-OPT1
# Practice: Multi-stage build
# Categories: Filesystem content + Image layer structure
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d AS builder
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        redis-server=5:7.0.15-1~deb12u7 && \
    rm -rf /var/lib/apt/lists/*

FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d
COPY --from=builder /usr/bin/redis-server                                    /usr/bin/redis-server
COPY --from=builder /usr/bin/redis-cli                                       /usr/bin/redis-cli
COPY --from=builder /usr/lib/aarch64-linux-gnu/libatomic.so.1                /usr/lib/aarch64-linux-gnu/
COPY --from=builder /usr/lib/aarch64-linux-gnu/liblzf.so.1                   /usr/lib/aarch64-linux-gnu/
COPY --from=builder /usr/lib/aarch64-linux-gnu/libjemalloc.so.2              /usr/lib/aarch64-linux-gnu/
COPY --from=builder /usr/lib/aarch64-linux-gnu/libssl.so.3                   /usr/lib/aarch64-linux-gnu/
COPY --from=builder /usr/lib/aarch64-linux-gnu/libcrypto.so.3                /usr/lib/aarch64-linux-gnu/
RUN ldconfig
