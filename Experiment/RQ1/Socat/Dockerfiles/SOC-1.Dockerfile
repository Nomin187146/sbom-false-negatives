# =============================================================
# RQ1 Experiment: socat
# Test ID: SOC-1
# Matrix cell: Package manager × HTTP download
# Method: wget .deb file + dpkg -i
#
#   curl -sI http://deb.debian.org/debian/pool/main/s/socat/socat_1.7.4.4-2_arm64.deb
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    wget libssl3 libwrap0 && \
    rm -rf /var/lib/apt/lists/*

RUN wget -q http://deb.debian.org/debian/pool/main/s/socat/socat_1.7.4.4-2_arm64.deb -O /tmp/socat.deb && \
    dpkg -i /tmp/socat.deb && \
    rm /tmp/socat.deb
