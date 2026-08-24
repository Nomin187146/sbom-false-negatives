# =============================================================
# RQ1 Experiment: redis
# Test ID: RED-2
# Matrix cell: Package manager × Local build context
# Method: COPY .deb file + dpkg -i
#
#   wget http://deb.debian.org/debian/pool/main/r/redis/redis-server_7.0.15-1~deb12u6_arm64.deb
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

# Install dependencies needed by redis-server
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    redis-tools=5:7.0.15-1~deb12u6 && \
    rm -rf /var/lib/apt/lists/*

COPY redis-server_7.0.15-1~deb12u6_arm64.deb /tmp/redis-server.deb
RUN dpkg -i /tmp/redis-server.deb && \
    rm /tmp/redis-server.deb
