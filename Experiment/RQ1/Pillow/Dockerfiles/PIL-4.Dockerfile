# =============================================================
# RQ1 Experiment: pillow
# Test ID: PIL-4
# Matrix cell: Language pkg mgr × Dist repo (boundary case)
# Method: pip install --target to non-standard path
#
# pip creates .dist-info metadata in a non-standard location.
# Tests whether scanners search the full filesystem.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends python3 python3-pip && \
    rm -rf /var/lib/apt/lists/*

RUN pip install --break-system-packages --target=/opt/pillow pillow==9.3.0

ENV PYTHONPATH=/opt/pillow
