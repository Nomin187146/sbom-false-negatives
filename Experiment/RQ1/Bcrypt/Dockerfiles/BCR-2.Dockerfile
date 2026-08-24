# =============================================================
# RQ1 Experiment: bcrypt
# Test ID: BCR-2
# Matrix cell: Language pkg mgr × HTTP download
# Method: npm install from direct tarball URL
#
# npm fetches the tarball directly and triggers node-gyp.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    nodejs npm python3 g++ make && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN npm install https://registry.npmjs.org/bcrypt/-/bcrypt-4.0.1.tgz
