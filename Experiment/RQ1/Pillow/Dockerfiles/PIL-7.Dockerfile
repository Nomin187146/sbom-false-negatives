# =============================================================
# RQ1 Experiment: pillow
# Test ID: PIL-7
# Matrix cell: Language pkg mgr × Dist repo (boundary)
# Method: python -m venv + pip install
#
# Same as FLK-7 but with C extensions package.
# Metadata and compiled .so files are inside the venv.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends python3 python3-pip python3-venv && \
    rm -rf /var/lib/apt/lists/*

RUN python3 -m venv /app/venv && \
    /app/venv/bin/pip install pillow==9.3.0
