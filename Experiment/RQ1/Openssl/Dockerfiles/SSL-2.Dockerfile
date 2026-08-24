# =============================================================
# RQ1 Experiment: openssl
# Test ID: SSL-2
# Matrix cell: Package manager × Local build context
# Method: COPY .deb file + dpkg -i
#
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends libssl3 && \
    rm -rf /var/lib/apt/lists/*

COPY openssl_3.0.17-1~deb12u2_arm64.deb /tmp/openssl.deb

RUN dpkg -i /tmp/openssl.deb && \
    rm /tmp/openssl.deb