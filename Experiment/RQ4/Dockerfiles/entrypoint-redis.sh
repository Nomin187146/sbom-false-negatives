#!/bin/sh
# Deliberately does not forward arguments via "$@". A legitimate
# production entrypoint script would end with:
#   exec /usr/local/bin/redis-server "$@"
# so that operators can override behaviour at runtime. This
# script omits that forwarding, so any arguments passed via
# `docker run <image> redis-server --version` are received but
# never used. The container always launches the same hardcoded
# command regardless of what is appended at invocation time.
exec /usr/local/bin/redis-server
