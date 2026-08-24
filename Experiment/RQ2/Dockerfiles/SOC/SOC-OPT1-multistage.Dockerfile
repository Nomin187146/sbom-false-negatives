# =============================================================
# RQ2 Experiment: socat
# Test ID: SOC-OPT1
# Practice: Multi-stage build
# Category: Filesystem content + Image layer structure
#
# socat is non-fingerprinted. Expected result: NOT DETECTED
# by either scanner. No dpkg metadata in final stage and no
# binary classifier fallback available for socat.
#
# Libraries identified via ldd on builder binary.
# All non-standard libraries copied explicitly.
# =============================================================
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d AS builder
RUN apt-get update && \
    apt-get install -y --no-install-recommends socat && \
    rm -rf /var/lib/apt/lists/*

FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d
COPY --from=builder /usr/bin/socat                                          /usr/bin/socat
COPY --from=builder /usr/lib/aarch64-linux-gnu/libwrap.so.0                 /usr/lib/aarch64-linux-gnu/
COPY --from=builder /usr/lib/aarch64-linux-gnu/libssl.so.3                  /usr/lib/aarch64-linux-gnu/
COPY --from=builder /usr/lib/aarch64-linux-gnu/libcrypto.so.3               /usr/lib/aarch64-linux-gnu/
COPY --from=builder /usr/lib/aarch64-linux-gnu/libnsl.so.2                  /usr/lib/aarch64-linux-gnu/
COPY --from=builder /usr/lib/aarch64-linux-gnu/libtirpc.so.3                /usr/lib/aarch64-linux-gnu/
COPY --from=builder /usr/lib/aarch64-linux-gnu/libgssapi_krb5.so.2          /usr/lib/aarch64-linux-gnu/
COPY --from=builder /usr/lib/aarch64-linux-gnu/libkrb5.so.3                 /usr/lib/aarch64-linux-gnu/
COPY --from=builder /usr/lib/aarch64-linux-gnu/libk5crypto.so.3             /usr/lib/aarch64-linux-gnu/
COPY --from=builder /usr/lib/aarch64-linux-gnu/libkrb5support.so.0          /usr/lib/aarch64-linux-gnu/
COPY --from=builder /usr/lib/aarch64-linux-gnu/libkeyutils.so.1             /usr/lib/aarch64-linux-gnu/
RUN ldconfig