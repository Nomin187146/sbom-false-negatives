# =============================================================
# RQ2 Experiment: flask
# Test ID: FLK-OPT2
# Practice: SlimToolkit (automated image minimization)
# Category: Filesystem + Layer
#
# Step 1: docker build -f FLK-OPT2-slim.Dockerfile -t rq2-flk-preslim .
# Step 2: slim build \
#           --target rq2-flk-preslim \
#           --tag rq2-flk-opt2 \
#           --http-probe=true \
#           --http-probe-cmd GET:/ \
#           --publish-port 8080
# Step 3: ./scan_rq2.sh FLK-OPT2 rq2-flk-opt2 "flask|Flask" python flask
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d
RUN apt-get update && \
    apt-get install -y --no-install-recommends python3 python3-pip && \
    rm -rf /var/lib/apt/lists/*
RUN pip install --break-system-packages \
        flask==2.2.3 \
        "werkzeug==2.3.8"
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