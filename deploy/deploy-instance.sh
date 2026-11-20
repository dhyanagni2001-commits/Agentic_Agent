#!/bin/sh
set -eu
: "${PROJECT_ID:?Set PROJECT_ID}" "${REGION:=us-west1}" "${AR_REPO:=a3}" "${BUCKET:=${PROJECT_ID}-a3-state}" "${SA:=a3-agent}" "${IMAGE_TAG:?Set a unique IMAGE_TAG}"
: "${TAILSCALE_LAPTOP_IP:?Set the laptop Tailscale IPv4 address}" "${TELEGRAM_ALLOWED_USER_ID:?Set the Telegram numeric user ID}"
: "${IMAP_USERNAME:?Set the test Gmail address}" "${A3_EMAIL_RECIPIENT_ALLOWLIST:?Set comma-separated test recipients}"
IMAGE="${IMAGE:-$REGION-docker.pkg.dev/$PROJECT_ID/$AR_REPO/agent:$IMAGE_TAG}"
if [ "${SKIP_BUILD:-0}" != 1 ]; then
  gcloud builds submit --project="$PROJECT_ID" --region="$REGION" --config=cloudbuild.yaml --substitutions="_IMAGE=$IMAGE" .
fi
gcloud beta run instances deploy a3-agent --project="$PROJECT_ID" --image="$IMAGE" --region="$REGION" --cpu=1 --memory=1Gi --port=8080 \
  --no-invoker-iam-check \
  --service-account="$SA@$PROJECT_ID.iam.gserviceaccount.com" \
  --set-env-vars="^~^A3_LOCAL_BASE_URL=http://${TAILSCALE_LAPTOP_IP}:11434~A3_LOCAL_MODEL=gemma4-a3:e4b~A3_LOCAL_SOCKS_PROXY=socks5://127.0.0.1:1055~TELEGRAM_ALLOWED_USER_ID=${TELEGRAM_ALLOWED_USER_ID}~TELEGRAM_ALLOWED_USERS=${TELEGRAM_ALLOWED_USER_ID}~IMAP_HOST=imap.gmail.com~IMAP_USERNAME=${IMAP_USERNAME}~SMTP_HOST=smtp.gmail.com~SMTP_PORT=465~A3_EMAIL_RECIPIENT_ALLOWLIST=${A3_EMAIL_RECIPIENT_ALLOWLIST}~A3_BRAVE_MONTHLY_QUERY_LIMIT=${A3_BRAVE_MONTHLY_QUERY_LIMIT:-100}~A3_TIMEZONE=${A3_TIMEZONE:-America/Los_Angeles}~A3_WEATHER_LAT=${A3_WEATHER_LAT:-34.0522}~A3_WEATHER_LON=${A3_WEATHER_LON:--118.2437}~A3_CLOUD_FALLBACK_MODEL=${A3_CLOUD_FALLBACK_MODEL:-nvidia/nemotron-3-ultra-550b-a55b}~A3_CLEAN_RESTART_SECONDS=${A3_CLEAN_RESTART_SECONDS:-10800}" \
  --set-secrets=TAILSCALE_AUTHKEY=tailscale-authkey:latest,NVIDIA_API_KEY=nvidia-api-key:latest,TELEGRAM_BOT_TOKEN=telegram-bot-token:latest,API_SERVER_KEY=api-server-key:latest,CALENDAR_ICS_URL=calendar-ics-url:latest,IMAP_PASSWORD=imap-password:latest,BRAVE_SEARCH_API_KEY=brave-search-api-key:latest \
  --clear-volumes --clear-volume-mounts \
  --add-volume="mount-path=/mnt/agent-state,type=cloud-storage,bucket=$BUCKET,readonly=false,mount-options=uid=1000;gid=1000;file-mode=600;dir-mode=700"
