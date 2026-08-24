# =============================================================
# RQ2 Experiment: flask
# Test ID: FLK-OPT1
# Practice: Multi-stage build
# Category: Filesystem content + Image layer structure
#
# Matches RQ1 baseline exactly: debian:bookworm-slim,
# python3 via apt-get, flask via pip --break-system-packages.
# Werkzeug pinned to 2.3.8 for compatibility with flask 2.2.3
# (Werkzeug 3.x removed url_quote which flask 2.2.3 requires).
# Final stage copies only package source code —
# .dist-info metadata directories deliberately excluded.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d AS builder
RUN apt-get update && \
    apt-get install -y --no-install-recommends python3 python3-pip && \
    rm -rf /var/lib/apt/lists/*
RUN pip install --break-system-packages \
        flask==2.2.3 \
        "werkzeug==2.3.8"

FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d
RUN apt-get update && \
    apt-get install -y --no-install-recommends python3 && \
    rm -rf /var/lib/apt/lists/*
COPY --from=builder /usr/local/lib/python3.11/dist-packages/flask        /usr/local/lib/python3.11/dist-packages/flask
COPY --from=builder /usr/local/lib/python3.11/dist-packages/werkzeug     /usr/local/lib/python3.11/dist-packages/werkzeug
COPY --from=builder /usr/local/lib/python3.11/dist-packages/jinja2       /usr/local/lib/python3.11/dist-packages/jinja2
COPY --from=builder /usr/local/lib/python3.11/dist-packages/markupsafe   /usr/local/lib/python3.11/dist-packages/markupsafe
COPY --from=builder /usr/local/lib/python3.11/dist-packages/click        /usr/local/lib/python3.11/dist-packages/click
COPY --from=builder /usr/local/lib/python3.11/dist-packages/itsdangerous /usr/local/lib/python3.11/dist-packages/itsdangerous
