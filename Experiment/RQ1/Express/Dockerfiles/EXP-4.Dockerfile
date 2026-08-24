# =============================================================
# RQ1 Experiment: express
# Test ID: EXP-4
# Matrix cell: Direct placement × Local build context
# Method: COPY pre-installed node_modules directory
#
# package.json files inside node_modules are preserved.
# No npm involved in this image — files placed directly.
#
# Pre-step: Create node_modules in build context:
#   mkdir exp-modules && cd exp-modules
#   npm install express@4.17.3
#   (the node_modules/ directory is what gets copied)
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends nodejs && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY node_modules/ /app/node_modules/
