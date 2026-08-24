# =============================================================
# RQ1 Experiment: bcrypt
# Test ID: BCR-4
# Matrix cell: Direct placement × Local build context
# Method: COPY pre-installed node_modules directory
#
# package.json files preserved. Compiled .node binary files
# are also present inside node_modules/bcrypt/lib/binding/.
#
# Pre-step: Create node_modules in build context:
#   mkdir bcr-modules && cd bcr-modules
#   npm install bcrypt@4.0.1  (needs python3, g++, make)
#   (the node_modules/ directory is what gets copied)
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends nodejs && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY bcrypt-node_modules/node_modules/ /app/node_modules/
