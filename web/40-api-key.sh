#!/bin/sh
# Runs at container start: writes the access key into a config snippet that only nginx reads.
set -eu
if [ -z "${API_KEY:-}" ]; then echo "API_KEY is not set (check your .env file)" >&2; exit 1; fi
# Only characters that would break the nginx config line are refused: spaces and control characters,
# double quotes, backslashes and dollar signs. Everything else (/ + = # ; ! @ etc.) is fine.
if printf '%s' "$API_KEY" | grep -q '[^[:graph:]]' || printf '%s' "$API_KEY" | grep -q '["\\$]' \
   || [ "$(printf '%s' "$API_KEY" | wc -l)" -ne 0 ]; then
  echo "API_KEY must not contain spaces, line breaks, double quotes, backslashes or dollar signs. Check .env (save it with Unix line endings) or generate a key with: openssl rand -hex 32" >&2
  exit 1
fi
umask 077
printf 'proxy_set_header X-API-Key "%s";\n' "$API_KEY" > /tmp/api-key.conf
