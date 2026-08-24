# =============================================================
# RQ2 Experiment: express
# Test ID: EXP-OPT-SLIM
# Practice: Automated image minimization (SlimToolkit)
# Categories: Filesystem content + Image layer structure
#
# Step 1: Build this image normally
#   docker build -f EXP-OPT-SLIM.Dockerfile -t rq2-exp-preslim .
#
# Step 2: Run SlimToolkit to minimize
#   slim build --target rq2-exp-preslim --tag rq2-exp-opt-slim \
#     --http-probe-cmd /
#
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
