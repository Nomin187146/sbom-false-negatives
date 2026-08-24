# =============================================================
# RQ1 Experiment: redis
# Test ID: RED-5
# Matrix cell: Compilation × Local build context
# Method: COPY source + make + make install
#
#   wget https://download.redis.io/releases/redis-7.0.15.tar.gz
#   tar -xzf redis-7.0.15.tar.gz
#   mv redis-7.0.15 redis-src
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    gcc make libc6-dev && \
    rm -rf /var/lib/apt/lists/*

COPY redis-src/ /tmp/redis/
RUN cd /tmp/redis && \
    make -j$(nproc) && \
    make install && \
    rm -rf /tmp/redis
