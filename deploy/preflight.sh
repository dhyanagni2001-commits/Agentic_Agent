#!/bin/sh
set -eu

failures=0
check_command() {
  if command -v "$1" >/dev/null 2>&1; then
    echo "PASS command: $1"
  else
    echo "FAIL command missing: $1"
    failures=$((failures + 1))
  fi
}

for command in python3.14 docker gcloud ollama tailscale; do check_command "$command"; done

if command -v python3.14 >/dev/null 2>&1; then
  python3.14 -c 'import sys; assert sys.version_info >= (3,14)' && echo "PASS Python >= 3.14" || failures=$((failures + 1))
fi
if command -v docker >/dev/null 2>&1; then
  docker info >/dev/null 2>&1 && echo "PASS Docker daemon" || { echo "FAIL Docker daemon is not running"; failures=$((failures + 1)); }
fi
if command -v gcloud >/dev/null 2>&1; then
  gcloud beta run instances deploy --help >/dev/null 2>&1 && echo "PASS Cloud Run Instances CLI" || { echo "FAIL update gcloud/install beta Instances support"; failures=$((failures + 1)); }
fi
if command -v ollama >/dev/null 2>&1; then
  ollama list >/dev/null 2>&1 && echo "PASS Ollama service" || { echo "FAIL Ollama service"; failures=$((failures + 1)); }
fi
if command -v tailscale >/dev/null 2>&1; then
  if tailscale status >/dev/null 2>&1 || { [ -S "${A3_TAILSCALE_SOCKET:-$PWD/.tailscale/tailscaled.sock}" ] && tailscale --socket="${A3_TAILSCALE_SOCKET:-$PWD/.tailscale/tailscaled.sock}" status >/dev/null 2>&1; }; then
    echo "PASS Tailscale connection"
  else
    echo "FAIL Tailscale connection"
    failures=$((failures + 1))
  fi
fi

[ "$failures" -eq 0 ] || { echo "$failures preflight check(s) failed"; exit 1; }
echo "All preflight checks passed"
