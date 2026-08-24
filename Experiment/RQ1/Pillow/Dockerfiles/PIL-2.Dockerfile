# =============================================================
# RQ1 Experiment: pillow
# Test ID: PIL-2
# Matrix cell: Language pkg mgr × HTTP download
# Method: pip install from direct wheel URL
#
# Pre-built wheel with compiled .so files included.
# pip creates .dist-info as usual.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends python3 python3-pip && \
    rm -rf /var/lib/apt/lists/*

RUN pip install --break-system-packages \
    https://files.pythonhosted.org/packages/78/8c/ae0c7cfb6cae4eb0946b7369258f78e3104c22eeffda45ad6228bc0838f5/Pillow-9.3.0-cp311-cp311-manylinux_2_17_aarch64.manylinux2014_aarch64.whl
