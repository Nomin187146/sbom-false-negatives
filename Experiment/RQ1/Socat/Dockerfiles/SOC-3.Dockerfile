# =============================================================
# RQ1 Experiment: socat
# Test ID: SOC-3
# Matrix cell: Compilation × Git repository
# Method: git clone + autoconf + ./configure + make + make install
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    git ca-certificates gcc make libc6-dev autoconf yodl && \
    rm -rf /var/lib/apt/lists/*

RUN git clone --branch tag-1.7.4.4 --depth 1 https://repo.or.cz/socat.git /tmp/socat && \
    cd /tmp/socat && \
    autoconf && \
    ./configure --disable-openssl && \
    make -j$(nproc) && \
    make install && \
    rm -rf /tmp/socat
