# =============================================================
# RQ1 Experiment: redis
# Test ID: RED-3
# Matrix cell: Compilation × Git repository
# Method: git clone + make + make install
#
# Redis build is simple: no ./configure step needed.
# Minimal build deps: gcc, make, libc6-dev.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    git ca-certificates gcc make libc6-dev && \
    rm -rf /var/lib/apt/lists/*

RUN git clone --branch 7.0.15 --depth 1 https://github.com/redis/redis.git /tmp/redis && \
    cd /tmp/redis && \
    make -j$(nproc) && \
    make install && \
    rm -rf /tmp/redis
