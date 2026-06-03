#!/bin/sh
set -eu

PUBLIC_CDP_PORT="${SANDBOX_BROWSER_CDP_PORT:-9222}"
INTERNAL_CDP_PORT="${CHROME_INTERNAL_CDP_PORT:-9223}"

socat "TCP-LISTEN:${PUBLIC_CDP_PORT},fork,reuseaddr,bind=0.0.0.0" "TCP:127.0.0.1:${INTERNAL_CDP_PORT}" &

exec chromium-browser \
  --headless \
  --no-sandbox \
  --disable-gpu \
  --disable-dev-shm-usage \
  --remote-debugging-address=127.0.0.1 \
  "--remote-debugging-port=${INTERNAL_CDP_PORT}" \
  "--remote-allow-origins=*" \
  about:blank

