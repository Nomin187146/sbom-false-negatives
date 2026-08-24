# =============================================================
# RQ2 Experiment: openssl
# Test ID: SSL-OPT2
# Practice: UPX packing
# Category: Binary content modification
#
# Installs openssl via apt-get (matching RQ1 baseline), then
# compresses the binary with UPX. The dpkg metadata remains
# intact on the filesystem. Only the binary content changes.
# The key question: does Syft's binary fingerprint classifier
# still match a UPX-compressed binary?
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        openssl=3.0.17-1~deb12u2 \
        wget \
        xz-utils \
        ca-certificates && \
    rm -rf /var/lib/apt/lists/*
RUN wget -q https://github.com/upx/upx/releases/download/v4.2.1/upx-4.2.1-arm64_linux.tar.xz \
        -O /tmp/upx.tar.xz && \
    tar -xf /tmp/upx.tar.xz -C /tmp && \
    mv /tmp/upx-4.2.1-arm64_linux/upx /usr/local/bin/upx && \
    rm -rf /tmp/upx*
RUN upx --best /usr/bin/openssl