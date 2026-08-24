# Compiled-from-source vs apt, for sed (a command-line binary).
#   compiled: /compiled/sed     apt: /bin/sed

FROM debian:bookworm-slim AS builder
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential ca-certificates curl && rm -rf /var/lib/apt/lists/*
WORKDIR /src
RUN curl -fsSL https://ftp.gnu.org/gnu/sed/sed-4.9.tar.gz | tar xz
RUN cd sed-4.9 && ./configure --prefix=/opt/pkg && make && make install

FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends sed && rm -rf /var/lib/apt/lists/*
COPY --from=builder /opt/pkg/bin/sed /compiled/sed
CMD ["true"]
