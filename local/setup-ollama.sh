#!/bin/sh
set -eu
ollama pull gemma4:e4b
ollama create gemma4-a3:e4b -f "$(dirname "$0")/Modelfile.a3"
curl --noproxy '*' --fail --max-time 3 http://127.0.0.1:11434/api/tags >/dev/null
if lsof -nP -iTCP:11434 -sTCP:LISTEN | grep -E '(^|[[:space:]])(\*|0\.0\.0\.0|\[::\]):11434' >/dev/null; then
  echo "ERROR: Ollama is publicly listening" >&2
  exit 1
fi
echo "Ollama local model created; run local/tailscale-serve.sh next."
