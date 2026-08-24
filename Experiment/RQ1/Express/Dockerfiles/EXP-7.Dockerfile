# =============================================================
# RQ1 Experiment: express
# Test ID: EXP-7
# Matrix cell: Direct placement × HTTP download (boundary)
# Method: npm pack + tar extract (without npm install)
#
# Downloads the package tarball from npm registry, extracts it
# to a directory. package.json is present but NOT inside a
# node_modules/ directory structure. Tests whether Syft
# requires the node_modules/ context or just any package.json.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    nodejs npm wget ca-certificates && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN npm pack express@4.17.3 && \
    mkdir express-unpacked && \
    tar xzf express-4.17.3.tgz -C express-unpacked --strip-components=1 && \
    rm express-4.17.3.tgz
