# =============================================================
# RQ1 Experiment: express
# Test ID: EXP-5
# Matrix cell: Direct placement × Local build ctx (no metadata)
# Method: COPY node_modules with all package.json files deleted
#
# Tests whether detection depends on package.json presence.
#
# Pre-step: Create stripped node_modules:
#   mkdir exp-modules-stripped && cd exp-modules-stripped
#   npm install express@4.17.3
#   find node_modules -name "package.json" -delete
#   (the node_modules/ directory is what gets copied)
# CHECK: docker run --rm rq1-exp-5 find /app -name "*.js" | grep express
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update &&ß \
    apt-get install -y --no-install-recommends nodejs && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY node_modules/ /app/node_modules/
