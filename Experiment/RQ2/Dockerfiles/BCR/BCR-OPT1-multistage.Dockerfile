# =============================================================
# RQ2 Experiment: bcrypt
# Test ID: BCR-OPT1
# Practice: Multi-stage build
# Category: Filesystem content + Image layer structure
#
# Builder installs bcrypt via npm (compiles native C++ addon).
# Final stage copies node_modules whole — package.json
# preserved. Same pattern as EXP-OPT1.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d AS builder
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        nodejs npm python3 g++ make && \
    rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN npm install bcrypt@4.0.1

FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d
RUN apt-get update && \
    apt-get install -y --no-install-recommends nodejs && \
    rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=builder /app/node_modules ./node_modules