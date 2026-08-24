# =============================================================
# RQ1 Experiment: openssl
# Test ID: SSL-7
# Matrix cell: Direct placement × Local build context
# Method: COPY precompiled binary from local build context
#
# The openssl binary and libraries were compiled separately
# and placed in openssl-compiled/ before building this image.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

COPY openssl-compiled/usr/local/bin/openssl /usr/local/bin/openssl
COPY openssl-compiled/usr/local/lib/ /usr/local/lib/

RUN ldconfig