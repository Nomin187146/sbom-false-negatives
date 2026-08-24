# =============================================================
# RQ1 Experiment: redis
# Test ID: RED-7
# Matrix cell: Direct placement × Local build context
# Method: COPY precompiled binary from local build context
#
# Pre-step: Extract compiled redis from RED-3 or RED-4 image:
#   docker run --rm rq1-red-3 sh -c "tar cf - /usr/local/bin/redis-*" | tar xf - -C redis-compiled/
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

COPY redis-compiled/usr/local/bin/ /usr/local/bin/
