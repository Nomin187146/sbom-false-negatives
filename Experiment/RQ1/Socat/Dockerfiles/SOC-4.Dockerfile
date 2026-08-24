# =============================================================
# RQ1 Experiment: socat
# Test ID: SOC-4
# Matrix cell: Compilation × HTTP download
# Method: wget tarball + ./configure + make + make install
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    wget ca-certificates gcc make libc6-dev && \
    rm -rf /var/lib/apt/lists/*

RUN wget -q http://www.dest-unreach.org/socat/download/socat-1.7.4.4.tar.gz -O /tmp/socat.tar.gz && \
    tar -xzf /tmp/socat.tar.gz -C /tmp && \
    cd /tmp/socat-1.7.4.4 && \
    ./configure --disable-openssl && \
    make -j$(nproc) && \
    make install && \
    rm -rf /tmp/socat-1.7.4.4 /tmp/socat.tar.gz
