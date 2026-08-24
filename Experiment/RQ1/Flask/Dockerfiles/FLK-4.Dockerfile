# =============================================================
# RQ1 Experiment: flask
# Test ID: FLK-4
# Matrix cell: Language pkg mgr × Dist repo (boundary case)
# Method: pip install --target to non-standard path
#
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends python3 python3-pip && \
    rm -rf /var/lib/apt/lists/*

RUN pip install --break-system-packages --target=/opt/flask flask==2.2.3

ENV PYTHONPATH=/opt/flask
