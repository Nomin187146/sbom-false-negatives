# =============================================================
# RQ1 Experiment: iperf3
# Test ID: IPF-3
# Matrix cell: Compilation × Git repository
# Method: git clone + ./configure + make + make install
#
# iperf3 uses autotools: ./configure && make && make install
# May need ./bootstrap.sh if configure is missing from git.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    git ca-certificates gcc make libc6-dev autoconf automake libtool && \
    rm -rf /var/lib/apt/lists/*

RUN git clone --branch 3.12 --depth 1 https://github.com/esnet/iperf.git /tmp/iperf3 && \
    cd /tmp/iperf3 && \
    ./configure --disable-openssl && \
    make -j$(nproc) && \
    make install && \
    ldconfig && \
    rm -rf /tmp/iperf3
