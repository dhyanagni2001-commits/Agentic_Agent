#!/bin/sh
set -eu
script_directory=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
state_directory="${A3_LOCAL_STATE_DIR:-$script_directory/../.tailscale}"
proxy_port="${A3_OLLAMA_PROXY_PORT:-11435}"
mkdir -p "$state_directory"
if ! curl -fsS --max-time 2 "http://127.0.0.1:$proxy_port/api/tags" >/dev/null 2>&1; then
  nohup python3 "$script_directory/ollama_proxy.py" >"$state_directory/ollama-proxy.log" 2>&1 &
  echo $! >"$state_directory/ollama-proxy.pid"
  attempts=0
  until curl -fsS --max-time 2 "http://127.0.0.1:$proxy_port/api/tags" >/dev/null 2>&1; do
    attempts=$((attempts + 1))
    [ "$attempts" -lt 20 ] || { echo "Ollama proxy failed to start" >&2; exit 1; }
    sleep 1
  done
fi
run_tailscale() {
  if [ -n "${A3_TAILSCALE_SOCKET:-}" ]; then
    tailscale --socket="$A3_TAILSCALE_SOCKET" "$@"
  else
    tailscale "$@"
  fi
}
run_tailscale serve reset >/dev/null 2>&1 || true
run_tailscale serve --bg --tcp=11434 "tcp://127.0.0.1:$proxy_port"
run_tailscale serve status
