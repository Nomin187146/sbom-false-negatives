# =============================================================
# RQ1 Experiment: socat
# Test ID: SOC-2
# Matrix cell: Package manager × Local build context
# Method: COPY .deb file + dpkg -i
#
# Pre-step: Download the .deb file to the build context:
#   wget http://deb.debian.org/debian/pool/main/s/socat/socat_1.7.4.4-2_arm64.deb
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    libssl3 libwrap0 && \
    rm -rf /var/lib/apt/lists/*

COPY socat_1.7.4.4-2_arm64.deb /tmp/socat.deb
RUN dpkg -i /tmp/socat.deb && \
    rm /tmp/socat.deb
