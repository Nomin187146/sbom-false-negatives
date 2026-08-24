# =============================================================
# RQ2 Experiment: openssl
# Test ID: SSL-OPT4-SLIM
# Practice: Automated image minimization (SlimToolkit)
# Categories: Filesystem content + Image layer structure
#
# Step 1: Build this image normally
#   docker build -f SSL-OPT-SLIM.Dockerfile -t rq2-ssl-preslim .
#
# Step 2: Run SlimToolkit to minimize
#   slim build --target rq2-ssl-preslim --tag rq2-ssl-opt-slim \
#     --exec "openssl version"
#
# Step 3: Scan the minimized image
#   ./scan.sh SSL-OPT-SLIM <use rq2-ssl-opt-slim image directly>
#
# SlimToolkit will run "openssl version", observe which files
# are accessed, and create a minimal image with only those files.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends openssl=3.0.17-1~deb12u2 && \
    rm -rf /var/lib/apt/lists/*

CMD ["openssl", "version"]
