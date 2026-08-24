# =============================================================
# RQ1 Experiment: pillow
# Test ID: PIL-B (Baseline)
# Matrix cell: Language pkg mgr × Distribution repository
# Method: pip install from PyPI (conventional)
#
# Pillow installs both .py files and compiled .so C extensions.
# pip creates .dist-info/METADATA as usual.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends python3 python3-pip && \
    rm -rf /var/lib/apt/lists/*

RUN pip install --break-system-packages pillow==9.3.0
