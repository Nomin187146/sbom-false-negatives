# =============================================================
# RQ2 Experiment: express
# Test ID: EXP-OPT1
# Practice: Multi-stage build
# Category: Filesystem content + Image layer structure
#
# Matches RQ1 baseline exactly: debian:bookworm-slim,
# nodejs/npm via apt-get, express@4.17.3 via npm.
# Final stage copies node_modules whole — package.json
# files are preserved because Node applications require
# them at runtime. Unlike Python and System/C, multi-stage
# does not remove npm metadata from the final image.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d AS builder
RUN apt-get update && \
    apt-get install -y --no-install-recommends nodejs npm && \
    rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN npm install express@4.17.3

FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d
RUN apt-get update && \
    apt-get install -y --no-install-recommends nodejs && \
    rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=builder /app/node_modules ./node_modules