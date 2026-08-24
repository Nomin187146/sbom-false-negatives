# =============================================================
# RQ2 Experiment: flask
# Test ID: FLK-OPT-SLIM
# Practice: Automated image minimization (SlimToolkit)
# Categories: Filesystem content + Image layer structure
#
# Step 1: Build this image normally
#   docker build -f FLK-OPT-SLIM.Dockerfile -t rq2-flk-preslim .
#
# Step 2: Run SlimToolkit to minimize
#   slim build --target rq2-flk-preslim --tag rq2-flk-opt-slim \
#     --http-probe-cmd /
#
# SlimToolkit will start the Flask app, send HTTP probes,
# and build a minimal image with only accessed files.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends python3 python3-pip && \
    rm -rf /var/lib/apt/lists/*

RUN pip install --break-system-packages flask==2.2.3

COPY <<'EOF' /app/app.py
from flask import Flask
app = Flask(__name__)

@app.route('/')
def hello():
    return 'ok'

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8080)
EOF

EXPOSE 8080
CMD ["python3", "/app/app.py"]
