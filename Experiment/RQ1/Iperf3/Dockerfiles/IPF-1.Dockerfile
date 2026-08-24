# =============================================================
# RQ1 Experiment: iperf3
# Test ID: IPF-1
# Matrix cell: Package manager × HTTP download
# Method: wget .deb file + dpkg -i
#
#   curl -sI http://deb.debian.org/debian/pool/main/i/iperf3/iperf3_3.12-1+deb12u2_arm64.deb
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    wget libiperf0 && \
    rm -rf /var/lib/apt/lists/*

RUN wget -q http://deb.debian.org/debian/pool/main/i/iperf3/iperf3_3.12-1+deb12u2_arm64.deb -O /tmp/iperf3.deb && \
    dpkg -i /tmp/iperf3.deb && \
    rm /tmp/iperf3.deb
