# =============================================================
# RQ2 Experiment: express
# Test ID: EXP-OPT4
# Practice: SlimToolkit (automated image minimization)
# Category: Filesystem + Layer
#
# Step 1: docker build -f EXP-OPT4-slim.Dockerfile -t rq2-exp-preslim .
# Step 2: slim build \
#           --target rq2-exp-preslim \
#           --tag rq2-exp-opt4 \
#           --http-probe=true \
#           --http-probe-cmd "GET:/" \
#           --publish-port 8080
# Step 3: rm -rf results/EXP-OPT4
#         ./scan_rq2.sh EXP-OPT4 rq2-exp-opt4 "express" node express
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d
RUN apt-get update && \
    apt-get install -y --no-install-recommends nodejs npm && \
    rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN npm install express@4.17.3
COPY <<'EOF' /app/app.js
const express = require('express');
const app = express();
app.get('/', (req, res) => res.send('ok'));
app.listen(8080);
EOF
EXPOSE 8080
CMD ["node", "/app/app.js"]