# =============================================================
# RQ2 Experiment: express
# Test ID: EXP-OPT5
# Practice: Webpack bundling
# Category: Filesystem content modification
#
# Builder installs express and webpack, bundles app.js into
# a single bundle.js. Final stage receives only bundle.js —
# no node_modules, no package.json files.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d AS builder
RUN apt-get update && \
    apt-get install -y --no-install-recommends nodejs npm && \
    rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN npm install express@4.17.3 webpack webpack-cli --save-dev
COPY <<'EOF' /app/app.js
const express = require('express');
const app = express();
app.get('/', (req, res) => res.send('ok'));
app.listen(3000);
EOF
RUN cat > webpack.config.js << 'WEBPACK'
const path = require('path');
module.exports = {
  entry: './app.js',
  output: { filename: 'bundle.js', path: path.resolve(__dirname, 'dist') },
  target: 'node',
  mode: 'production'
};
WEBPACK
RUN npx webpack

FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d
RUN apt-get update && \
    apt-get install -y --no-install-recommends nodejs && \
    rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=builder /app/dist/bundle.js .
CMD ["node", "bundle.js"]