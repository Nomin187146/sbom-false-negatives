# =============================================================
# RQ1 Experiment: redis
# Test ID: RED-4
# Matrix cell: Compilation × HTTP download
# Method: wget tarball + make + make install
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    wget ca-certificates gcc make libc6-dev && \
    rm -rf /var/lib/apt/lists/*

RUN wget -q https://download.redis.io/releases/redis-7.0.15.tar.gz -O /tmp/redis.tar.gz && \
    tar -xzf /tmp/redis.tar.gz -C /tmp && \
    cd /tmp/redis-7.0.15 && \
    make -j$(nproc) && \
    make install && \
    rm -rf /tmp/redis-7.0.15 /tmp/redis.tar.gz
