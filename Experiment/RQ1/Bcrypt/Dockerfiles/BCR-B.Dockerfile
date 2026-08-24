# =============================================================
# RQ1 Experiment: bcrypt
# Test ID: BCR-B (Baseline)
# Matrix cell: Language pkg mgr × Distribution repository
# Method: npm install from npm registry (conventional)
#
# bcrypt is a native addon — npm triggers node-gyp to compile
# C++ code during installation. Requires build tools.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    nodejs npm python3 g++ make && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN npm install bcrypt@4.0.1
