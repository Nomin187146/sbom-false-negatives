# =============================================================
# RQ1 Experiment: iperf3
# Test ID: IPF-7
# Matrix cell: Direct placement × Local build context
# Method: COPY precompiled binary from local build context
#
# Pre-step: Build IPF-4 first, then extract binary and library:
#   docker run --rm rq1-ipf-4 sh -c "tar cf - /usr/local/bin/iperf3 /usr/local/lib/libiperf*" | tar xf - -C iperf3-compiled/
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

COPY iperf3-compiled/usr/local/bin/ /usr/local/bin/
COPY iperf3-compiled/usr/local/lib/ /usr/local/lib/

RUN ldconfig
