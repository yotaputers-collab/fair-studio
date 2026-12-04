#!/bin/sh
# Runs at container start: writes the access key into a config snippet that only nginx reads.
set -eu
if [ -z "${API_KEY:-}" ]; then echo "API_KEY is not set" >&2; exit 1; fi
if printf '%s' "$API_KEY" | grep -q '[^[:alnum:]_.:+=-]'; then
  echo "API_KEY may only contain letters, digits and _ . : + = -  (use: openssl rand -hex 32)" >&2; exit 1
fi
umask 077
printf 'proxy_set_header X-API-Key "%s";\n' "$API_KEY" > /tmp/api-key.conf
