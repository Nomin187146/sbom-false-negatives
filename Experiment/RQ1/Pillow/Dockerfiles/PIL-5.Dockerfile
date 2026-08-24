# =============================================================
# RQ1 Experiment: pillow
# Test ID: PIL-5
# Matrix cell: Direct placement × HTTP download
# Method: wget wheel + manual extract (without .dist-info)
#
# Bypasses pip entirely. The .dist-info directory is deleted.
# The compiled .so files (C extensions) remain in PIL/.
# This tests whether .so files alone enable detection.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    python3 wget ca-certificates unzip && \
    rm -rf /var/lib/apt/lists/*

RUN SITE=$(python3 -c "import site; print(site.getsitepackages()[0])") && \
    wget -q https://files.pythonhosted.org/packages/78/8c/ae0c7cfb6cae4eb0946b7369258f78e3104c22eeffda45ad6228bc0838f5/Pillow-9.3.0-cp311-cp311-manylinux_2_17_aarch64.manylinux2014_aarch64.whl -O /tmp/pillow.whl && \
    unzip -q /tmp/pillow.whl -d "$SITE" && \
    rm -rf "$SITE"/Pillow-9.3.0.dist-info && \
    rm /tmp/pillow.whl
