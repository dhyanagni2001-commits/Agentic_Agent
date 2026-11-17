# CSCI 599 Assignment 3 — Hybrid Personal Assistant

This repository implements Hermes with deterministic hybrid routing between local Gemma 4 through Ollama/Tailscale and NVIDIA NIM in the cloud. It includes four skills, five proactive capabilities, enforced human approval for email sends, durable memory snapshots, a grader web UI, and Cloud Run Instance deployment automation.

## Architecture

```text
Browser / Telegram -> Hermes :8081 -> hybrid proxy :8082
                                      |-- NIM cloud API (direct)
                                      `-- SOCKS5 :1055 -> Tailscale TCP Serve :11434
                                                                   -> allowlisting proxy :11435
                                                                   -> Ollama loopback :11434

Local HERMES_HOME <- consistent snapshots -> GCS bucket mount
Scheduler -> briefing / alerts / recap / heartbeat / snapshots -> Telegram
```

Hermes owns conversations, Telegram, tools, and the API server. `router/app.py` is configured as Hermes's OpenAI-compatible model provider. It classifies requests before any model receives content. Cloud requests use NVIDIA NIM; local requests use a dedicated HTTP client forced through the Tailscale SOCKS proxy. Routing logs contain identifiers and metadata only—never prompts.

## Routing policy

Rules run in this order: simulated/real rate limit, private content, long context, explicit reasoning/tool intent, auxiliary task, simple task, then cloud default. Hermes supplies tool schemas and a large system prompt on normal turns, so task complexity is classified from the current user request while full conversation size still controls the long-context rule. Private work goes to Gemma when available and is **held without cloud disclosure** when Gemma is offline. Simple work falls back to cloud, so the agent continues answering while the laptop is off. Create `$HERMES_HOME/SIMULATE_429` to reversibly force local routing.

Every request emits `route_decision`, `model_call`, and `route_result` JSON records sharing `requestId`. Fields include target, reason, served model, success, and latency. Prompt text is intentionally absent.

## Features

- Calendar: `a3_calendar` provides read-only iCalendar events, free gaps, and conflict detection.
- Email: `a3_email_unread`, `a3_email_search`, and `a3_email_draft` provide unread summaries, full-inbox/sender search, and allowlisted local drafts; HTML-only bodies are converted to visible text while attachments are ignored, and `send_email` is separately approval-gated.
- Web search: `a3_web_search` returns Brave Search results wrapped as untrusted data. It is user-invoked only and enforces a persistent 100-query monthly cap by default.
- Deadline tracker: `deadline_tracker` reports Markdown deadlines, days remaining, and Git dirty-state checks.
- Proactive work: 07:30 briefing, ten-minute alert polling, 21:00 recap, five-minute heartbeat, and 15-minute snapshots.

External email/calendar/web text is marked untrusted and common instruction-injection patterns are neutralized. Background memory review is disabled. Chat and jobs append to one journal; one consolidation writer should update memory files. SQLite online backup prevents inconsistent database snapshots.

## Security model

The container runs as UID 1000. Startup logs UID, GID, and effective capabilities. Production should additionally set a read-only root filesystem and drop all capabilities in the Cloud Run Instance settings if supported by the current beta CLI. Secrets come only from Secret Manager.

Email send authorization is deny-by-default. The recipient must match `A3_EMAIL_RECIPIENT_ALLOWLIST`; every non-Telegram surface can only draft. Hermes' native gateway approval blocks the tool thread until the configured Telegram user approves or the request times out. The approval rule includes a SHA-256 digest of the exact recipient, subject, and body, so changing any field requires a new approval.

See `SECURITY_AUDIT.md` for the full threat model and verified attacks.

## Local setup

Requirements: Python 3.14, Docker, gcloud beta, Ollama, and Tailscale.

```bash
python3.14 -m venv .venv
.venv/bin/pip install -e '.[test]'
.venv/bin/pytest
cp .env.example .env                 # fill locally; never commit
./local/setup-ollama.sh
./local/tailscale-serve.sh
```

Confirm Ollama listens only on `127.0.0.1`. `local/tailscale-serve.sh` starts a loopback-only proxy that accepts only the Ollama endpoints used by this assignment, rewrites the protected Host header, and configures tailnet-only TCP Serve. Restrict the tailnet to the assignment devices. `ollama ps` must show context 65536 after a real request. Local inference sets `reasoning_effort: none` to avoid empty short answers.

Container startup configures Hermes v0.22.7 with `model.provider=custom`, `model.default=a3-hybrid`, and the router's loopback `/v1` endpoint. It installs and enables `plugins/a3`, which registers six callable tools and the `pre_tool_call` gate. `hermes plugins doctor --ci /app/plugins/a3` is part of validation.

Run the router locally:

```bash
set -a; . ./.env; set +a
.venv/bin/uvicorn router.app:app --host 127.0.0.1 --port 8082
```

## Cloud deployment

Use a supported Instances region such as `us-west1`. Do **not** use `gcloud run deploy`.

```bash
export PROJECT_ID=your-project REGION=us-west1 IMAGE_TAG=v1-$(date +%Y%m%d%H%M%S)
./deploy/setup-gcp.sh
./deploy/seed-secrets.sh
```

`seed-secrets.sh` prompts without echo and generates the API server key. Export non-secret `TAILSCALE_LAPTOP_IP`, `TELEGRAM_ALLOWED_USER_ID`, `IMAP_USERNAME`, and `A3_EMAIL_RECIPIENT_ALLOWLIST`. Then:

```bash
./deploy/deploy-instance.sh
gcloud beta run instances describe a3-agent --region "$REGION" --project "$PROJECT_ID"
PROJECT_ID="$PROJECT_ID" ./deploy/routing_log.sh
```

The startup sequence restores memory, starts userspace Tailscale with SOCKS5, starts the router, web UI, scheduler, and Hermes, and monitors all processes. SIGTERM takes a final snapshot. A clean exit every three hours lets the platform restart the instance; scheduler state prevents duplicate jobs.

## Memory and concurrency

`HERMES_HOME` remains on local container disk because Cloud Storage FUSE does not provide the lock/rename behavior SQLite needs. Every 15 minutes, SQLite online backup and profile files are packaged locally and copied to `/mnt/agent-state/snapshots`; the newest safe archive restores at boot. Zip-slip paths and symlinks are rejected. Chat and jobs append to `journal.jsonl` using an OS file lock. This design uses 1 GiB because Hermes is expected near 300 MiB idle; increase to 2 GiB only if measured peak use causes OOM restarts.

## Verification

```bash
.venv/bin/pytest -q
python3.14 -m compileall -q router plugins skills jobs memory tests
for file in deploy/*.sh local/*.sh; do sh -n "$file"; done
```

Before submission, complete `evidence/RUNBOOK.md`, run an uninterrupted 48-hour window, export Cloud Logging, perform the persistence tests, and record the video. Routing outage/recovery, performance measurements, and the public skill tap are already captured under `evidence/`. Credentials and grader URL belong only in Brightspace comments.

## Providers, versions, and attribution

- Agent: Hermes v0.22.7 installed from its git tag.
- Local: Ollama with `gemma4-a3:e4b` derived from `gemma4:e4b`, context 65536.
- Cloud: NVIDIA NIM, model selected in `A3_CLOUD_MODEL`; verify it live before the 48-hour run.
- Search: Brave Search API. Calendar: secret iCalendar URL. Email: Gmail IMAP read-only plus local drafts.
- Weather: `a3_weather` and the morning briefing use the keyless NOAA/National Weather Service API; briefing logs explicitly record whether live weather was available. Open-Meteo was removed after repeated TLS timeouts from both the Mac and cloud instance. News is not included or claimed.
- Reference scripts and assignment requirements came from the supplied course PDFs and `Assignment3_local_Gemma_scripts.zip`. No third-party application code was copied.

## Published skill

The advanced-option skill tap is public at `https://github.com/dhyanagni2001-commits/hermes-deadline-tracker`, commit `3d163f00cd0b7f8851257c55ad47d499fd188510`. A fresh Hermes install, install-time SAFE security verdict, audit, and fake-data run are preserved in `evidence/skill-install-transcript.txt`.
