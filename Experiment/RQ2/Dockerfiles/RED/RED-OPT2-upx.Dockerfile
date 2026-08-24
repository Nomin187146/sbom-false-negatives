# =============================================================
# RQ2 Experiment: redis
# Test ID: RED-OPT2
# Practice: UPX packing
# Category: Binary content modification
#
# /usr/bin/redis-server on Debian is a symlink to
# /usr/bin/redis-check-rdb. UPX must target the real binary.
# dpkg metadata remains intact — only binary content changes.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        redis-server=5:7.0.15-1~deb12u7 \
        wget \
        xz-utils \
        ca-certificates && \
    rm -rf /var/lib/apt/lists/*
RUN wget -q https://github.com/upx/upx/releases/download/v4.2.1/upx-4.2.1-arm64_linux.tar.xz \
        -O /tmp/upx.tar.xz && \
    tar -xf /tmp/upx.tar.xz -C /tmp && \
    mv /tmp/upx-4.2.1-arm64_linux/upx /usr/local/bin/upx && \
    rm -rf /tmp/upx*
RUN upx --best /usr/bin/redis-check-rdb