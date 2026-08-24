# =============================================================
# RQ2 Experiment: redis
# Test ID: RED-OPT3
# Practice: Binary stripping
# Category: Binary content modification
#
# Installs redis via apt-get (matching RQ1 baseline), then
# strips debug symbols from the real binary.
# /usr/bin/redis-server on Debian is a symlink to
# /usr/bin/redis-check-rdb — strip must target the real file.
# dpkg metadata remains intact. Only binary content changes.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        redis-server=5:7.0.15-1~deb12u7 \
        binutils && \
    rm -rf /var/lib/apt/lists/*
RUN strip --strip-all /usr/bin/redis-check-rdb
