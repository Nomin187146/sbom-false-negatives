# =============================================================
# RQ1 Experiment: openssl
# Test ID: SSL-3
# Matrix cell: Compilation × Git repository
# Method: git clone + ./config + make + make install
#
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    git ca-certificates gcc make libc6-dev perl && \
    rm -rf /var/lib/apt/lists/*

RUN git clone --branch openssl-3.0.17 --depth 1 https://github.com/openssl/openssl.git /tmp/openssl && \
    cd /tmp/openssl && \
    ./config && \
    make -j$(nproc) && \
    make install_sw && \
    rm -rf /tmp/openssl

RUN ldconfig

