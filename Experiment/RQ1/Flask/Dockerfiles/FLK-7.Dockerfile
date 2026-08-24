# =============================================================
# RQ1 Experiment: flask
# Test ID: FLK-7
# Matrix cell: Language pkg mgr × Dist repo (boundary)
# Method: python -m venv + pip install
#
# Metadata (.dist-info) is created inside the venv at a
# non-standard path: /app/venv/lib/python3.11/site-packages/
# Tests whether scanners find metadata inside virtual environments.
# Similar to FLK-4 (pip --target) but using the standard
# venv mechanism instead of --target flag.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends python3 python3-pip python3-venv && \
    rm -rf /var/lib/apt/lists/*

RUN python3 -m venv /app/venv && \
    /app/venv/bin/pip install flask==2.2.3
