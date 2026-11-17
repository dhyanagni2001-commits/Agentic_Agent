#!/bin/sh
set -eu

: "${PROJECT_ID:?Set PROJECT_ID}" "${SA:=a3-agent}"
trap 'stty echo 2>/dev/null || true' EXIT HUP INT TERM

put_secret() {
  secret_name="$1"
  prompt="$2"
  printf '%s: ' "$prompt" >&2
  stty -echo
  IFS= read -r value
  stty echo
  printf '\n' >&2
  if [ -z "$value" ]; then
    echo "Refusing empty secret: $secret_name" >&2
    exit 1
  fi
  if ! gcloud secrets describe "$secret_name" --project="$PROJECT_ID" >/dev/null 2>&1; then
    gcloud secrets create "$secret_name" --replication-policy=automatic --project="$PROJECT_ID" >/dev/null
  fi
  printf %s "$value" | gcloud secrets versions add "$secret_name" --data-file=- --project="$PROJECT_ID" >/dev/null
  gcloud secrets add-iam-policy-binding "$secret_name" --project="$PROJECT_ID" \
    --member="serviceAccount:$SA@$PROJECT_ID.iam.gserviceaccount.com" \
    --role=roles/secretmanager.secretAccessor >/dev/null
  unset value
  echo "Stored $secret_name" >&2
}

put_secret tailscale-authkey "Reusable tagged Tailscale auth key"
put_secret nvidia-api-key "NVIDIA NIM API key"
put_secret telegram-bot-token "Telegram bot token"
put_secret calendar-ics-url "Private test-calendar ICS URL"
put_secret imap-password "Test Gmail app password"
put_secret brave-search-api-key "Brave Search API key"

if ! gcloud secrets describe api-server-key --project="$PROJECT_ID" >/dev/null 2>&1; then
  gcloud secrets create api-server-key --replication-policy=automatic --project="$PROJECT_ID" >/dev/null
fi
python -c 'import secrets; print(secrets.token_urlsafe(48), end="")' | \
  gcloud secrets versions add api-server-key --data-file=- --project="$PROJECT_ID" >/dev/null
gcloud secrets add-iam-policy-binding api-server-key --project="$PROJECT_ID" \
  --member="serviceAccount:$SA@$PROJECT_ID.iam.gserviceaccount.com" \
  --role=roles/secretmanager.secretAccessor >/dev/null
echo "Stored generated api-server-key" >&2
