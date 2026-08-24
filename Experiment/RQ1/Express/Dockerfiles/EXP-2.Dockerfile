# =============================================================
# RQ1 Experiment: express
# Test ID: EXP-2
# Matrix cell: Language pkg mgr × HTTP download
# Method: npm install from direct tarball URL
#
# npm fetches the tarball directly, bypassing registry index.
# Still creates package.json in node_modules.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends nodejs npm && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN npm install https://registry.npmjs.org/express/-/express-4.17.3.tgz
