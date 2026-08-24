FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d AS builder
RUN apt-get update && apt-get install -y git build-essential && rm -rf /var/lib/apt/lists/*
WORKDIR /build
RUN git clone --branch 7.0.15 --depth 1 https://github.com/redis/redis.git . && make -j$(nproc) && make install PREFIX=/usr/local/redis
FROM debian:bookworm-slim@sha256:4724b8cc51e33e398f0e2e15e18d5ec2851ff0c2280647e1310bc1642182655d
COPY --from=builder /usr/local/redis/bin/redis-server /usr/local/bin/redis-server
CMD ["/usr/local/bin/redis-server", "--version"]
