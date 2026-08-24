# =============================================================
# RQ2 Experiment: iperf3
# Test ID: IPF-OPT1
# Practice: Multi-stage build
# Category: Filesystem content + Image layer structure
#
# iperf3 is non-fingerprinted. Expected result: NOT DETECTED
# by either scanner. No dpkg metadata in final stage and no
# binary classifier fallback available for iperf3.
#
# Libraries identified via ldd:
#   libiperf.so.0, libcrypto.so.3, libsctp.so.1
# libc.so.6 already present in base image — not copied.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d AS builder
RUN apt-get update && \
    apt-get install -y --no-install-recommends iperf3 && \
    rm -rf /var/lib/apt/lists/*

FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d
COPY --from=builder /usr/bin/iperf3                                      /usr/bin/iperf3
COPY --from=builder /usr/lib/aarch64-linux-gnu/libiperf.so.0             /usr/lib/aarch64-linux-gnu/
COPY --from=builder /usr/lib/aarch64-linux-gnu/libcrypto.so.3            /usr/lib/aarch64-linux-gnu/
COPY --from=builder /usr/lib/aarch64-linux-gnu/libsctp.so.1              /usr/lib/aarch64-linux-gnu/
RUN ldconfig