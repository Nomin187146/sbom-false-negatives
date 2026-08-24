# =============================================================
# RQ1 Experiment: bcrypt
# Test ID: BCR-7
# Matrix cell: Direct placement × HTTP download (boundary)
# Method: npm pack + tar extract (without npm install)
#
# Same as EXP-7 but with native addon package.
# Note: bcrypt's C++ addon is NOT compiled here because
# npm pack just downloads the source tarball. The .node
# binary files will be absent. Only package.json and .js
# source files are present.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    nodejs npm && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN npm pack bcrypt@4.0.1 && \
    mkdir bcrypt-unpacked && \
    tar xzf bcrypt-4.0.1.tgz -C bcrypt-unpacked --strip-components=1 && \
    rm bcrypt-4.0.1.tgz
