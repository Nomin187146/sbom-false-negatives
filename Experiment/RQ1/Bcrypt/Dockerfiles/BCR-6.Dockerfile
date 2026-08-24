# =============================================================
# RQ1 Experiment: bcrypt
# Test ID: BCR-6
# Matrix cell: Language pkg mgr × Dist repo (boundary)
# Method: npm install -g (global installation)
#
# Same as EXP-6 but with native addon package.
# bcrypt compiles C++ via node-gyp during global install.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    nodejs npm python3 g++ make && \
    rm -rf /var/lib/apt/lists/*

RUN npm install -g bcrypt@4.0.1
