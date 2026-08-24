# =============================================================
# RQ1 Experiment: iperf3
# Test ID: IPF-5
# Matrix cell: Compilation × Local build context
# Method: COPY source + ./configure + make + make install
#
#   wget https://downloads.es.net/pub/iperf/iperf-3.12.tar.gz
#   tar -xzf iperf-3.12.tar.gz
#   mv iperf-3.12 iperf3-src
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    gcc make libc6-dev && \
    rm -rf /var/lib/apt/lists/*

COPY iperf3-src/ /tmp/iperf3/
RUN cd /tmp/iperf3 && \
    ./configure --disable-openssl && \
    make -j$(nproc) && \
    make install && \
    ldconfig && \
    rm -rf /tmp/iperf3
