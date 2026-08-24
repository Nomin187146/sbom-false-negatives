FROM debian:bookworm-slim
RUN apt-get update && apt-get install -y openssl && \
    rm -rf /var/lib/dpkg/info/openssl.* && \
    sed -i '/^Package: openssl$/,/^$/d' /var/lib/dpkg/status
CMD ["openssl", "version"]
