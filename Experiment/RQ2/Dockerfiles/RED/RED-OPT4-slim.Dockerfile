# =============================================================
# RQ2 Experiment: redis
# Test ID: RED-OPT4
# Practice: SlimToolkit (automated image minimization)
# Category: Filesystem + Layer
#
# Step 1: docker build -f RED-OPT4-slim.Dockerfile -t rq2-red-preslim .
# Step 2: slim build --target rq2-red-preslim --tag rq2-red-opt4 \
#           --http-probe=false \
#           --exec "redis-server --version"
# Step 3: ./scan_rq2.sh RED-OPT4 "" "redis" system_c redis-server
#         (skip build step — image already built by SlimToolkit)
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        redis-server=5:7.0.15-1~deb12u7 && \
    rm -rf /var/lib/apt/lists/*
CMD ["redis-server", "--version"]
