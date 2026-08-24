# =============================================================
# RQ1 Experiment: bcrypt
# Test ID: BCR-1
# Matrix cell: Language pkg mgr × Git repository
# Method: npm install from GitHub URL
#
# npm clones the repo and triggers node-gyp to compile C++.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    nodejs npm python3 g++ make git ca-certificates && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN npm install kelektiv/node.bcrypt.js#v4.0.1
