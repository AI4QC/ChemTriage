#!/bin/bash
# Make sure the login node has a proxy listening. Run on the login node.
#
# The proxy lives here rather than inside each job because compute nodes have
# no route out and several jobs may run at once: one service, many forwards.
#
#   bash scripts/ensure_cluster_proxy.sh          # start if not already up
#   bash scripts/ensure_cluster_proxy.sh --restart
set -uo pipefail
PORT=8317
CONF="$HOME/.cli-proxy-api/config.yaml"
BIN="$HOME/bin/cli-proxy-api"

if [ "${1:-}" = "--restart" ]; then
  # The bracket keeps this pattern from matching the command line that carries
  # it, which is how an earlier version of this killed its own shell.
  pkill -u "$USER" -f "bin/cli[-]proxy-api" 2>/dev/null
  sleep 2
fi

KEY=$(sed -n '/^api-keys:/,/^[^ ]/p' "$CONF" | sed -n 's/^ *- *"\(.*\)"/\1/p' | head -1)
if [ -z "$KEY" ]; then echo "no api key in $CONF" >&2; exit 1; fi

if curl -sf "http://127.0.0.1:$PORT/v1/models" -H "Authorization: Bearer $KEY" >/dev/null; then
  echo "proxy already up on 127.0.0.1:$PORT"
  exit 0
fi

nohup "$BIN" -config "$CONF" > "$HOME/cliproxy.log" 2>&1 &
for _ in $(seq 1 30); do
  curl -sf "http://127.0.0.1:$PORT/v1/models" -H "Authorization: Bearer $KEY" >/dev/null && {
    echo "proxy started on 127.0.0.1:$PORT"; exit 0; }
  sleep 1
done
echo "proxy did not come up; see ~/cliproxy.log" >&2
tail -5 "$HOME/cliproxy.log" >&2
exit 1
