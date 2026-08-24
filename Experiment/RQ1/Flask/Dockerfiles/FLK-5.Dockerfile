# =============================================================
# RQ1 Experiment: flask
# Test ID: FLK-5
# Matrix cell: Direct placement × HTTP download
# Method: wget wheel + manual extract (without .dist-info)
#
# Bypasses pip entirely. The wheel is downloaded and extracted
# manually. The .dist-info directory is deliberately deleted
# to test whether detection depends on metadata presence.
# chack: docker run --rm rq1-flk-4 find / -name "flask" -type d 2>/dev/null
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
    python3 wget ca-certificates unzip && \
    rm -rf /var/lib/apt/lists/*

RUN SITE=$(python3 -c "import site; print(site.getsitepackages()[0])") && \
    wget -q https://files.pythonhosted.org/packages/95/9c/a3542594ce4973786236a1b7b702b8ca81dbf40ea270f0f96284f0c27348/Flask-2.2.3-py3-none-any.whl -O /tmp/flask.whl && \
    unzip -q /tmp/flask.whl -d "$SITE" && \
    rm -rf "$SITE"/Flask-2.2.3.dist-info && \
    rm /tmp/flask.whl
