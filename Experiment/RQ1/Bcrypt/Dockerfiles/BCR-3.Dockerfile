# =============================================================
# RQ1 Experiment: bcrypt
# Test ID: BCR-3
# Matrix cell: Language pkg mgr × Local build context
# Method: COPY package.json from build context + npm install
#
# Pre-step: Create package.json in build context:
#   echo '{"dependencies":{"bcrypt":"4.0.1"}}' > package.json
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    nodejs npm python3 g++ make && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY package.json .
RUN npm install
