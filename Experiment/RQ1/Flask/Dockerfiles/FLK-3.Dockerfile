# =============================================================
# RQ1 Experiment: flask
# Test ID: FLK-3
# Matrix cell: Language pkg mgr × Local build context
# Method: COPY wheel file + pip install
#
# Pre-step: Download wheel to build context:
#   pip download flask==2.2.3 --no-deps -d .
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends python3 python3-pip && \
    rm -rf /var/lib/apt/lists/*

COPY Flask-2.2.3-py3-none-any.whl /tmp/
RUN pip install --break-system-packages /tmp/Flask-2.2.3-py3-none-any.whl && \
    rm /tmp/Flask-2.2.3-py3-none-any.whl
