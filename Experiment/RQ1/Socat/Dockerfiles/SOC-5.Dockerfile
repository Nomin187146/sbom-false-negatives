# =============================================================
# RQ1 Experiment: socat
# Test ID: SOC-5
# Matrix cell: Compilation × Local build context
# Method: COPY source + ./configure + make + make install
#
#   wget http://www.dest-unreach.org/socat/download/socat-1.7.4.4.tar.gz
#   tar -xzf socat-1.7.4.4.tar.gz
#   mv socat-1.7.4.4 socat-src
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    gcc make libc6-dev && \
    rm -rf /var/lib/apt/lists/*

COPY socat-src/ /tmp/socat/
RUN cd /tmp/socat && \
    ./configure --disable-openssl && \
    make -j$(nproc) && \
    make install && \
    rm -rf /tmp/socat
