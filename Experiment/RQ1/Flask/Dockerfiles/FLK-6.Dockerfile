# =============================================================
# RQ1 Experiment: flask
# Test ID: FLK-6
# Matrix cell: Direct placement × Local build context
# Method: COPY the .py files AND the .dist-info metadata
#         (metadata-preserving direct placement, no pip install)
#
# Pre-step: Extract flask source files from wheel:
#   pip download flask==2.2.3 --no-deps -d /tmp
#   unzip /tmp/Flask-2.2.3-py3-none-any.whl -d flask-extracted/
#   (copies both the flask/ directory and Flask-2.2.3.dist-info/)
# Check: docker run --rm rq1-flk-6 ls /usr/local/lib/python3.11/dist-packages/
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends python3 && \
    rm -rf /var/lib/apt/lists/*

COPY flask-extracted/flask/ /usr/local/lib/python3.11/dist-packages/flask/
COPY flask-extracted/Flask-2.2.3.dist-info/ /usr/local/lib/python3.11/dist-packages/Flask-2.2.3.dist-info/
