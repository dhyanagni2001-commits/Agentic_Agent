#!/bin/sh
set -eu

export PORT="${PORT:-8080}"
export HERMES_PORT="${HERMES_PORT:-8081}"
export ROUTER_PORT="${ROUTER_PORT:-8082}"
export HERMES_HOME="${HERMES_HOME:-/var/lib/hermes}"
export A3_SNAPSHOT_DIR="${A3_SNAPSHOT_DIR:-/mnt/agent-state/snapshots}"
TAILSCALE_SOCKET="${HERMES_HOME}/tailscale/tailscaled.sock"
TAILSCALE_STATE="${A3_TAILSCALE_STATE:-/mnt/agent-state/tailscale/tailscaled.state}"
mkdir -p "$HERMES_HOME" "$(dirname "$TAILSCALE_SOCKET")" "$(dirname "$TAILSCALE_STATE")" "$A3_SNAPSHOT_DIR"

rm -rf "$HERMES_HOME/plugins/a3"
mkdir -p "$HERMES_HOME/plugins"
cp -R /app/plugins/a3 "$HERMES_HOME/plugins/a3"
HERMES="${HERMES_BIN:-/opt/hermes/.venv/bin/hermes}"
"$HERMES" config set model.default a3-hybrid >/dev/null
"$HERMES" config set model.provider custom >/dev/null
"$HERMES" config set model.base_url "http://127.0.0.1:${ROUTER_PORT}/v1" >/dev/null
"$HERMES" config set model.key_env CUSTOM_API_KEY >/dev/null
"$HERMES" config set model.api_mode chat_completions >/dev/null
"$HERMES" config set plugins.enabled '["a3"]' >/dev/null
"$HERMES" config set tools.connectors.enabled false >/dev/null
export CUSTOM_API_KEY="${API_SERVER_KEY:?API_SERVER_KEY is required}"
export A3_ROUTER_API_KEY="$CUSTOM_API_KEY"
export TELEGRAM_ALLOWED_USERS="${TELEGRAM_ALLOWED_USERS:-${TELEGRAM_ALLOWED_USER_ID:-}}"

echo "{\"kind\":\"isolation_report\",\"timestamp\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\",\"uid\":\"$(id -u)\",\"gid\":\"$(id -g)\",\"capabilities\":\"$(grep CapEff /proc/self/status | awk '{print $2}')\"}"
echo "{\"kind\":\"lifecycle\",\"timestamp\":\"$(date -u +%Y-%m-%dT%H:%M:%SZ)\",\"reason\":\"startup\"}"
python -c 'from memory.state import restore_latest; import os; p=restore_latest(os.environ["A3_SNAPSHOT_DIR"], os.environ["HERMES_HOME"]); print("restore", p or "none")'
for profile_item in SOUL.md deadlines.md; do
  if [ -e "/app/profile/$profile_item" ]; then
    cp "/app/profile/$profile_item" "$HERMES_HOME/$profile_item"
  fi
done
for profile_item in USER.md memory; do
  if [ ! -e "$HERMES_HOME/$profile_item" ] && [ -e "/app/profile/$profile_item" ]; then
    cp -R "/app/profile/$profile_item" "$HERMES_HOME/$profile_item"
  fi
done

tailscaled --tun=userspace-networking --socks5-server=127.0.0.1:1055 --state="$TAILSCALE_STATE" --socket="$TAILSCALE_SOCKET" &
TAILSCALE_PID=$!
i=0
until tailscale --socket="$TAILSCALE_SOCKET" status --json >/dev/null 2>&1; do
  i=$((i + 1)); [ "$i" -lt 30 ] || break; sleep 1
done
tailscale --socket="$TAILSCALE_SOCKET" up --authkey="$TAILSCALE_AUTHKEY" --hostname=a3-cloud-agent --reset

uvicorn router.app:app --host 127.0.0.1 --port "$ROUTER_PORT" &
ROUTER_PID=$!
python /app/deploy/web_ui.py &
WEB_PID=$!
python -m jobs.scheduler &
SCHEDULER_PID=$!

export API_SERVER_ENABLED=true API_SERVER_HOST=127.0.0.1 API_SERVER_PORT="$HERMES_PORT"
"$HERMES" gateway run --external-supervisor &
AGENT_PID=$!

snapshot() {
  python -m jobs.runner snapshot || true
}
shutdown() {
  snapshot
  for process in "$AGENT_PID" "$SCHEDULER_PID" "$WEB_PID" "$ROUTER_PID" "$TAILSCALE_PID"; do kill -TERM "$process" 2>/dev/null || true; done
  wait || true
}
trap 'shutdown; exit 0' TERM INT

STARTED_AT=$(date +%s)
while kill -0 "$AGENT_PID" 2>/dev/null && kill -0 "$WEB_PID" 2>/dev/null && kill -0 "$ROUTER_PID" 2>/dev/null && kill -0 "$SCHEDULER_PID" 2>/dev/null; do
  NOW=$(date +%s)
  if [ $((NOW - STARTED_AT)) -ge "${A3_CLEAN_RESTART_SECONDS:-10800}" ]; then
    echo '{"kind":"lifecycle","reason":"scheduled_clean_restart"}'
    shutdown
    exit 75
  fi
  sleep 5
done
shutdown
exit 1
