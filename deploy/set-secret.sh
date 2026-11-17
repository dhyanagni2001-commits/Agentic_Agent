#!/bin/sh
set -eu

: "${PROJECT_ID:?Set PROJECT_ID}" "${1:?Usage: set-secret.sh SECRET_NAME [PROMPT]}" "${SA:=a3-agent}"
secret_name="$1"
prompt="${2:-Secret value}"
trap 'stty echo 2>/dev/null || true' EXIT HUP INT TERM

printf '%s: ' "$prompt" >&2
stty -echo
IFS= read -r value
stty echo
printf '\n' >&2
if [ -z "$value" ]; then
  echo "Refusing an empty secret" >&2
  exit 1
fi
case "$secret_name" in
  tailscale-authkey)
    case "$value" in
      tskey-auth-*) ;;
      *) echo "Invalid Tailscale auth key: expected a reusable key beginning tskey-auth-" >&2; exit 1 ;;
    esac
    case "$value" in
      *' '*) echo "Invalid Tailscale auth key: spaces are not allowed" >&2; exit 1 ;;
    esac
    ;;
  imap-password)
    value=$(printf %s "$value" | tr -d ' ')
    if [ "${#value}" -ne 16 ]; then
      echo "Invalid Gmail app password: expected the 16-character app password" >&2
      exit 1
    fi
    ;;
esac
if ! gcloud secrets describe "$secret_name" --project="$PROJECT_ID" >/dev/null 2>&1; then
  gcloud secrets create "$secret_name" --replication-policy=automatic --project="$PROJECT_ID" >/dev/null
fi
printf %s "$value" | gcloud secrets versions add "$secret_name" --data-file=- --project="$PROJECT_ID" >/dev/null
unset value
gcloud secrets add-iam-policy-binding "$secret_name" --project="$PROJECT_ID" \
  --member="serviceAccount:$SA@$PROJECT_ID.iam.gserviceaccount.com" \
  --role=roles/secretmanager.secretAccessor >/dev/null
echo "Stored $secret_name securely in Secret Manager." >&2
