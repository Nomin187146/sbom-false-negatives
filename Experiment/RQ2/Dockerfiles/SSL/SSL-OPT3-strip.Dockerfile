# =============================================================
# RQ2 Experiment: openssl
# Test ID: SSL-OPT3
# Practice: Binary stripping
# Category: Binary content modification
#
# Installs openssl via apt-get (matching RQ1 baseline), then
# strips debug symbols from the binary and shared libraries.
# dpkg metadata remains intact. Only binary content changes.
# The key question: does Syft's binary fingerprint classifier
# still match a stripped binary?
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        openssl=3.0.17-1~deb12u2 \
        binutils && \
    rm -rf /var/lib/apt/lists/*
RUN strip --strip-all /usr/bin/openssl && \
    strip --strip-all /usr/lib/aarch64-linux-gnu/libssl.so.3 && \
    strip --strip-all /usr/lib/aarch64-linux-gnu/libcrypto.so.3