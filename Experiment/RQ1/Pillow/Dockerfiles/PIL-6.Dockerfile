# =============================================================
# RQ1 Experiment: pillow
# Test ID: PIL-6
# Matrix cell: Direct placement × Local build context
# Method: COPY the PIL directory AND the .dist-info metadata
#         (metadata-preserving direct placement, no pip install)
#
# Pre-step: Extract pillow from wheel:
#   pip download pillow==9.3.0 --no-deps --platform manylinux_2_17_aarch64 --python-version 311 --only-binary=:all: -d /tmp
#   unzip /tmp/Pillow-9.3.0-cp311-cp311-manylinux_2_17_aarch64.manylinux2014_aarch64.whl -d pillow-extracted/
#   (copies both the PIL/ directory and Pillow-9.3.0.dist-info/)
#
# pillow's PIL/ directory contains compiled .so files (C extensions)
# alongside .py files. This condition tests whether a copied package
# directory remains detectable when its ecosystem metadata is copied
# with it.
# Check: docker run --rm rq1-pil-6 ls /usr/local/lib/python3.11/dist-packages/
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends python3 && \
    rm -rf /var/lib/apt/lists/*

COPY pillow-extracted/PIL/ /usr/local/lib/python3.11/dist-packages/PIL/
COPY pillow-extracted/Pillow-9.3.0.dist-info/ /usr/local/lib/python3.11/dist-packages/Pillow-9.3.0.dist-info/
