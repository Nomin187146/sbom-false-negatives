# =============================================================
# RQ2 Experiment: pillow
# Test ID: PIL-OPT1
# Practice: Multi-stage build
# Categories: Filesystem content + Image layer structure
#
# Builder stage installs pillow via pip. Final stage copies
# only the PIL package directory (with .so files), NOT .dist-info.
# Tests whether compiled C extensions provide residual detection.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d AS builder

RUN apt-get update && \
    apt-get install -y --no-install-recommends python3 python3-pip && \
    rm -rf /var/lib/apt/lists/*

RUN pip install --break-system-packages pillow==9.3.0

FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends python3 && \
    rm -rf /var/lib/apt/lists/*

# Copy only the PIL code and .so files, NOT the .dist-info metadata
COPY --from=builder /usr/local/lib/python3.11/dist-packages/PIL/ /usr/local/lib/python3.11/dist-packages/PIL/
