# =============================================================
# RQ2 Experiment: redis
# Test ID: RED-OPT-SLIM
# Practice: Automated image minimization (SlimToolkit)
# Categories: Filesystem content + Image layer structure
#
# Step 1: Build this image normally
#   docker build -f RED-OPT-SLIM.Dockerfile -t rq2-red-preslim .
#
# Step 2: Run SlimToolkit to minimize
#   slim build --target rq2-red-preslim --tag rq2-red-opt-slim \
#     --exec "redis-server --version"
#
# redis-server --version prints version and exits immediately,
# giving SlimToolkit a clean execution to observe.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends redis-server=5:7.0.15-1~deb12u6 && \
    rm -rf /var/lib/apt/lists/*

CMD ["redis-server", "--version"]
