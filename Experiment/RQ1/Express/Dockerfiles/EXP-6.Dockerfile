# =============================================================
# RQ1 Experiment: express
# Test ID: EXP-6
# Matrix cell: Language pkg mgr × Dist repo (boundary)
# Method: npm install -g (global installation)
#
# Packages installed to /usr/local/lib/node_modules/ instead
# of project-level node_modules/. Syft's glob pattern is
# **/package.json which should match any path, but this
# verifies that global paths are indexed consistently.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends nodejs npm && \
    rm -rf /var/lib/apt/lists/*

RUN npm install -g express@4.17.3
