#!/bin/sh
set -eu

cd "$(dirname "$0")/.."
: "${PROJECT_ID:=bold-zoo-510918-h1}"
export PROJECT_ID

echo "Enter values only in this Terminal window; they are not printed or committed."
./deploy/set-secret.sh tailscale-authkey "Reusable Tailscale auth key (tskey-auth-...)"
./deploy/set-secret.sh imap-password "16-character Gmail app password"

printf 'Throwaway Gmail address: ' >&2
IFS= read -r imap_username
case "$imap_username" in
  *@*.*) ;;
  *) echo "Invalid email address" >&2; exit 1 ;;
esac

printf 'Single approved recipient email [%s]: ' "$imap_username" >&2
IFS= read -r approved_recipient
approved_recipient=${approved_recipient:-$imap_username}
case "$approved_recipient" in
  *@*.*) ;;
  *) echo "Invalid recipient email address" >&2; exit 1 ;;
esac

IMAP_USERNAME="$imap_username" A3_EMAIL_RECIPIENT_ALLOWLIST="$approved_recipient" .venv/bin/python - <<'PY'
import os
from pathlib import Path

path = Path(".env")
updates = {
    "IMAP_USERNAME": os.environ["IMAP_USERNAME"],
    "A3_EMAIL_RECIPIENT_ALLOWLIST": os.environ["A3_EMAIL_RECIPIENT_ALLOWLIST"],
}
lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
result = []
seen = set()
for line in lines:
    key = line.split("=", 1)[0] if "=" in line else ""
    if key in updates:
        result.append(f"{key}={updates[key]}")
        seen.add(key)
    else:
        result.append(line)
for key, value in updates.items():
    if key not in seen:
        result.append(f"{key}={value}")
path.write_text("\n".join(result) + "\n", encoding="utf-8")
path.chmod(0o600)
PY

echo "Private deployment inputs are configured."
