# =============================================================
# RQ1 Experiment: pillow
# Test ID: PIL-3
# Matrix cell: Language pkg mgr × Local build context
# Method: COPY wheel file + pip install
#
# Pre-step: Download wheel to build context:
#   pip download pillow==9.3.0 --no-deps --platform manylinux_2_17_aarch64 --python-version 311 --only-binary=:all: -d .
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends python3 python3-pip && \
    rm -rf /var/lib/apt/lists/*

COPY Pillow-9.3.0-cp311-cp311-manylinux_2_17_aarch64.manylinux2014_aarch64.whl /tmp/
RUN pip install --break-system-packages /tmp/Pillow-9.3.0-cp311-cp311-manylinux_2_17_aarch64.manylinux2014_aarch64.whl && \
    rm /tmp/Pillow-9.3.0-cp311-cp311-manylinux_2_17_aarch64.manylinux2014_aarch64.whl
