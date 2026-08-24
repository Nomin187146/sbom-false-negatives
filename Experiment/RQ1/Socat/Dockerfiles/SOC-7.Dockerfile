# =============================================================
# RQ1 Experiment: socat
# Test ID: SOC-7
# Matrix cell: Direct placement × Local build context
# Method: COPY precompiled binary from local build context
#
# Build SOC-3 or SOC-4 first, then extract binary:
#   docker run --rm rq1-soc-4 sh -c "tar cf - /usr/local/bin/socat /usr/local/bin/procan /usr/local/bin/filan" | tar xf - -C socat-compiled/
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

COPY socat-compiled/usr/local/bin/ /usr/local/bin/
