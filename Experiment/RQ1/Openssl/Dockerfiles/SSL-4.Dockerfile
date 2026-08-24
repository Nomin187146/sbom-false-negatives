# =============================================================
# RQ1 Experiment: openssl
# Test ID: SSL-4
# Matrix cell: Compilation × HTTP download
# Method: wget tarball + ./config + make + make install_sw
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    wget gcc make libc6-dev perl ca-certificates && \
    rm -rf /var/lib/apt/lists/*

RUN wget -q https://www.openssl.org/source/openssl-3.0.17.tar.gz -O /tmp/openssl.tar.gz && \
    tar -xzf /tmp/openssl.tar.gz -C /tmp && \
    cd /tmp/openssl-3.0.17 && \
    ./config && \
    make -j$(nproc) && \
    make install_sw && \
    rm -rf /tmp/openssl-3.0.17 /tmp/openssl.tar.gz

RUN ldconfig