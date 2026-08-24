# =============================================================
# RQ1 Experiment: iperf3
# Test ID: IPF-4
# Matrix cell: Compilation × HTTP download
# Method: wget tarball + ./configure + make + make install
#
# Official tarball includes pre-generated ./configure script.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    wget ca-certificates gcc make libc6-dev && \
    rm -rf /var/lib/apt/lists/*

RUN wget -q https://downloads.es.net/pub/iperf/iperf-3.12.tar.gz -O /tmp/iperf3.tar.gz && \
    tar -xzf /tmp/iperf3.tar.gz -C /tmp && \
    cd /tmp/iperf-3.12 && \
    ./configure --disable-openssl && \
    make -j$(nproc) && \
    make install && \
    ldconfig && \
    rm -rf /tmp/iperf-3.12 /tmp/iperf3.tar.gz
