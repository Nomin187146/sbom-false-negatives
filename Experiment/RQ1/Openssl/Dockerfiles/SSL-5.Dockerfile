# =============================================================
# RQ1 Experiment: openssl
# Test ID: SSL-5
# Matrix cell: Compilation × Local build context
# Method: COPY source directory + ./config + make + make install_sw
#
# Source directory must be present in the local build
# context before building.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    gcc make libc6-dev perl && \
    rm -rf /var/lib/apt/lists/*

COPY openssl-3.0.17/ /tmp/openssl-3.0.17/

RUN cd /tmp/openssl-3.0.17 && \
    ./config && \
    make -j$(nproc) && \
    make install_sw && \
    rm -rf /tmp/openssl-3.0.17

RUN ldconfig