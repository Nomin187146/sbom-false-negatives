# =============================================================
# RQ1 Experiment: pillow
# Test ID: PIL-1
# Matrix cell: Language pkg mgr × Git repository
# Method: pip install from GitHub URL
#
# pip compiles C extensions from source and creates .dist-info.
# Needs build dependencies for C compilation.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    python3 python3-pip python3-dev python3-setuptools \
    git ca-certificates gcc libc6-dev \
    libjpeg62-turbo-dev zlib1g-dev libtiff-dev && \
    rm -rf /var/lib/apt/lists/*

RUN pip install --break-system-packages git+https://github.com/python-pillow/Pillow@9.3.0
