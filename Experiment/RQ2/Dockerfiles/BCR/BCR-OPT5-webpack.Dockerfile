# =============================================================
# RQ2 Experiment: bcrypt
# Test ID: BCR-OPT5
# Practice: Webpack bundling
# Category: Filesystem content modification
#
# bcrypt has a native C++ addon (.node file) that webpack
# cannot inline. node-loader copies it to dist/ alongside
# bundle.js. The final image has no package.json but retains
# the compiled .node addon.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d AS builder
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        nodejs npm python3 g++ make && \
    rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN npm install bcrypt@4.0.1 webpack webpack-cli node-loader --save-dev
COPY <<'EOF' /app/app.js
const bcrypt = require('bcrypt');
const hash = bcrypt.hashSync('test', 10);
console.log(hash);
EOF
RUN cat > webpack.config.js << 'WEBPACK'
const path = require('path');
module.exports = {
  entry: './app.js',
  output: { filename: 'bundle.js', path: path.resolve(__dirname, 'dist') },
  target: 'node',
  mode: 'production',
  module: {
    rules: [{ test: /\.node$/, use: 'node-loader' }]
  }
};
WEBPACK
RUN npx webpack

FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d
RUN apt-get update && \
    apt-get install -y --no-install-recommends nodejs && \
    rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=builder /app/dist/ ./dist/
CMD ["node", "dist/bundle.js"]