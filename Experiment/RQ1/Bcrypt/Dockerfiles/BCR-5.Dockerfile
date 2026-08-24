# =============================================================
# RQ1 Experiment: bcrypt
# Test ID: BCR-5
# Matrix cell: Direct placement × Local build ctx (no metadata)
# Method: COPY node_modules with all package.json files deleted
#
# Tests whether detection depends on package.json presence.
# Unlike express (EXP-5), bcrypt's node_modules still contains
# compiled .node binary files (C++ native addon) after
# package.json deletion. This tests whether compiled artifacts
# enable detection when metadata is absent.
#
# Pre-step: Create stripped node_modules:
#   mkdir bcr-modules-stripped && cd bcr-modules-stripped
#   npm install bcrypt@4.0.1  (needs python3, g++, make)
#   find node_modules -name "package.json" -delete
#   (the node_modules/ directory is what gets copied)
# Check: docker run --rm rq1-bcr-5 find /app -name "*.node"
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends nodejs && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY bcrypt-node_modules/node_modules/ /app/node_modules/
