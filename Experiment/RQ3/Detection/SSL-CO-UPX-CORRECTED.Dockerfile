# Case: SSL-CO-UPX-CORRECTED
# Purpose: Verify that UPX --best defeats Syft's binary fingerprint classifier
#          when the uncompressed build artifact is removed.
# Expected: Syft reports openssl 3.0.20 deb (apt noise) but NOT openssl 3.0.17 binary
# This corrects the original SSL-CO-UPX Dockerfile which left build/apps/openssl
# in the image as an unintended artifact, causing a false detection of 3.0.17.

FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d

RUN apt-get update && apt-get install -y \
    git \
    build-essential \
    libssl-dev \
    wget \
    && rm -rf /var/lib/apt/lists/*

# Download UPX ARM64 from GitHub releases
RUN wget -q https://github.com/upx/upx/releases/download/v4.2.1/upx-4.2.1-arm64_linux.tar.xz \
    -O /tmp/upx.tar.xz \
    && tar -xf /tmp/upx.tar.xz -C /tmp \
    && mv /tmp/upx-4.2.1-arm64_linux/upx /usr/local/bin/upx \
    && rm -rf /tmp/upx*

# Compile openssl from source
WORKDIR /build
RUN git clone --branch openssl-3.0.17 --depth 1 \
    https://github.com/openssl/openssl.git . \
    && ./config --prefix=/usr/local/openssl \
    && make -j$(nproc) \
    && make install_sw

# CRITICAL FIX: Remove the build directory to prevent build/apps/openssl
# from acting as an unintended detection target for Syft's glob pattern **/openssl
RUN rm -rf /build

# Pack the installed binary with UPX
RUN upx --best /usr/local/openssl/bin/openssl

CMD ["/usr/local/openssl/bin/openssl", "version"]
