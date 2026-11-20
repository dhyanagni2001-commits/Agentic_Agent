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

Rules run in this order: simulated/real rate limit, private content, long context, explicit reasoning/tool intent, auxiliary task, simple task, then cloud default. Hermes supplies tool schemas and a large system prompt on normal turns, so task complexity is classified from the current user request while full conversation size still controls the long-context rule. **Privacy is classified over every user turn in the conversation** (system and tool messages are not scanned): once a conversation contains a private message, later public follow-ups stay local too (`privacy_sensitive_history`), because the full history travels with each request. Start a new conversation (`/new` in Telegram) to return to normal routing. Private work goes to Gemma when available and is **held without cloud disclosure** when Gemma is offline. Simple work falls back to cloud, so the agent continues answering while the laptop is off. To simulate a cloud rate limit reversibly, click **Simulate 429 on/off** in the web UI (or `POST /a3/simulate-429` with `{"enabled": true|false}` and the API key). This creates or removes `$HERMES_HOME/SIMULATE_429`. While it is on, routing logs show `local / rate_limited` with the laptop on, and `cloud / rate_limited_cloud_fallback` on the second NIM model with the laptop off; private requests are still held.

**Cloud failures.** A real NIM HTTP 429 or 5xx, or a transport error, starts a cooldown (Retry-After, clamped to 10–300 s; 30 s for 5xx). The failed turn is served immediately by local Gemma if it is reachable (`cloud_429_local_fallback`), otherwise by a second NIM model, `A3_CLOUD_FALLBACK_MODEL` (default `nvidia/nemotron-3-ultra-550b-a55b`, reason `cloud_429_fallback_model`). During the cooldown, cloud-bound turns go to local (`rate_limited`); if the laptop is off, non-private turns use the second cloud model (`rate_limited_cloud_fallback`) and private turns are still held. Cloud turns are never private, so falling back between cloud models never discloses private content. Both cloud models use the same NVIDIA account, so an account-wide outage is a residual risk.

Every request emits `route_decision`, `model_call`, and `route_result` JSON records sharing `requestId`. Fields include target, reason, served model, success, latency, and the names of the tools Hermes offered on that call (`toolNames`), which makes the agent's tool surface auditable. Prompt text is intentionally absent. The `auxiliary_task` rule exists for Hermes side calls carrying `X-A3-Auxiliary: true`; Hermes v0.22.7 does not send that header, so the rule is dormant in production and covered by tests only.

## Features

- Calendar: `a3_calendar` reads one day or a range of up to 14 days (`days=7` for "this week") and returns events, conflicts named by meeting title and time, and free workday gaps (08:00–18:00).
- Email: `a3_email_unread`, `a3_email_search`, and `a3_email_draft` provide unread summaries, full-inbox/sender search, and drafts/replies saved into the test mailbox's **Gmail Drafts folder** (IMAP APPEND with `\Draft`, any recipient, never sent; graders can check Drafts and see Sent unchanged); HTML-only bodies are converted to visible text while attachments are ignored, and `send_email` is separately approval-gated.
- Web search: `a3_web_search` returns Brave Search results wrapped as untrusted data. It is user-invoked only and enforces a persistent 100-query monthly cap by default.
- Deadline tracker: `deadline_tracker` reports Markdown deadlines, days remaining, and Git dirty-state checks.
- Memory: `a3_memory_recall` reads the persisted profile (`USER.md`) and context restored from GCS snapshots.
- Proactive work: 07:30 briefing (weather, calendar, deadlines, unread mail with a one-line summary each), ten-minute alert polling, 21:00 recap, five-minute heartbeat, and 15-minute snapshots. Briefing and recap use a catch-up window (until 09:30 / 23:30), so a restart at the scheduled minute delays them instead of skipping them; persisted scheduler state keeps them to once per day.
- Alert copies: every proactive alert delivered to Telegram is also placed in the test inbox as `[A3 alert] …` (IMAP APPEND, marked read so it never re-triggers alerts or unread summaries; not sent via SMTP, so Sent is unchanged). Graders can confirm alerts live without Telegram. Add test meetings 30–60 minutes ahead; alerts fire 20–40 minutes before start. Disable with `A3_ALERT_INBOX_COPY=false`.
- Recap: built from `journal.jsonl`: chat turns by route, tools used, jobs, alerts sent, upkeep counts; "Flagged for your review" (held private requests, drafts awaiting review, blocked sends); and tomorrow's meetings (early starts marked) plus deadlines due within a week.

External email/calendar/web text is marked untrusted and common instruction-injection patterns are neutralized. Background memory review is disabled. The router appends one content-free journal entry per chat turn (route, reason, tool names) and the jobs and email tools append theirs; entries never contain prompt or response text. SQLite online backup prevents inconsistent database snapshots.

## Security model

The agent's tools are pinned per platform in `deploy/start-agent.sh`: the web API gets only `memory` and the nine-tool `a3-personal` set; Telegram additionally gets `send_email`; cron and CLI get nothing. Hermes' built-in terminal, code execution, file, browser, URL fetch, and delegation tools are not available on any surface. The container runs as UID 1000. Startup logs UID, GID, and effective capabilities. Production should additionally set a read-only root filesystem and drop all capabilities in the Cloud Run Instance settings if supported by the current beta CLI. Secrets come only from Secret Manager.

Email send authorization is deny-by-default. The recipient must match `A3_EMAIL_RECIPIENT_ALLOWLIST`; every non-Telegram surface can only draft. Hermes' native gateway approval blocks the tool thread until the configured Telegram user approves or the request times out. The approval rule includes a SHA-256 digest of the exact recipient, subject, and body plus a fresh nonce, so every send asks again and changing any field requires a new approval. The tool handler then consumes a one-time pending record (ten-minute expiry) before SMTP, so it cannot send without a fresh gate decision.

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

Evidence is under `evidence/`: the validated 51-hour uninterrupted window (`48h-lifecycle.json`, 615 heartbeats, 221 snapshots, 307 alert scans with 11 alerts delivered, two briefings, two recaps), routing outage/recovery traces, performance measurements, persistence/restart tests, the post-fix live validation, and the public skill tap transcript. Credentials and the grader URL are only in Brightspace comments.

## Continuous-operation evidence: two logs

| Log | Build | Window (UTC) | Purpose |
|---|---|---|---|
| `evidence/48h-window.json`, `48h-lifecycle.json`, `48h-lifecycle-raw.json` | `20261112-final3` (gen 10) | 2026-11-12 19:42 → 11-14 22:55 (51.2 h) | The required uninterrupted 48-hour run. Validated by `evidence/run_window.py`: no image or configuration change, heartbeats every 5 min, snapshots every 15 min, all job failures recovered. |
| `evidence/final25-lifecycle.json`, `final25-monitor.jsonl` | `20261118-final25` (gen 37) | 2026-11-18 18:47 → 11-19 04:25 (9.6 h) | The separate log for the redeployed build, as the instructor asked ("redeploy needs a different log, to ensure you did not break anything"). Same checks (`evidence/build_log.py`): 116 heartbeats, 38 snapshots, 58 alert scans, briefing and recap, 0 failures, 0 restarts. The video was recorded on this build. |
| `evidence/final26-lifecycle.json`, `final26-monitor.jsonl` | `20261118-final26` (gen 38), **the submitted build** | 2026-11-19 04:33 → 11-20 05:12 (24.6 h, still running) | Identical code and image contents to final25. The only change is one setting, `A3_BRAVE_MONTHLY_QUERY_LIMIT` 1 → 100, because the 1-query cap was used up and web search would have failed for graders. It is covered by the free Brave credit, and auto-reload is off. Same checks, all passing (`"valid": true`): 296 heartbeats (max gap 5.0 min), 98 snapshots (max gap 15.9 min), 148 alert scans, 1 briefing, 2 recaps, 0 failed jobs, 0 restarts, 0 ERROR entries. Monitor: 292/292 checks passed. |

**What changed between the two builds.** These are harness fixes only. The primary cloud model (`nvidia/nemotron-3.5-lightning-30b-a3b`) and the local model (`gemma4-a3:e4b`) are unchanged.
- **Security:**
  - Pinned the tool list, which removed the shell tool from chat.
  - Whole-conversation privacy routing.
  - Single-use Telegram approvals.
- **Features:**
  - Real Gmail drafts.
  - Urgent-first unread summary.
  - Calendar conflict names.
  - Recap and briefing content.
  - Alert copy in the inbox.
- **Reliability:**
  - Startup retry.
  - Clean 413 response for oversized requests.
  - Planned restarts disabled for the grading window.
- **Rate limiting:**
  - A second NIM model (`nvidia/nemotron-3-ultra-550b-a55b`) used **only** as the rate-limit fallback when the laptop is off.
  - An authenticated rate-limit simulation switch.

Details: `PROCESS_LOG.md`, `SECURITY_AUDIT.md`, `evidence/live-validation.md`.

## Providers, versions, and attribution

- Agent: Hermes v0.22.7 installed from its git tag.
- Local: Ollama with `gemma4-a3:e4b` derived from `gemma4:e4b`, context 65536.
- Cloud: NVIDIA NIM, model selected in `A3_CLOUD_MODEL`; verify it live before the 48-hour run.
- Search: Brave Search API. Calendar: secret iCalendar URL. Email: Gmail IMAP read-only plus local drafts.
- Weather: `a3_weather` and the morning briefing use the keyless NOAA/National Weather Service API; briefing logs explicitly record whether live weather was available. Open-Meteo was removed after repeated TLS timeouts from both the Mac and cloud instance. News is not included or claimed.
- Reference scripts and assignment requirements came from the supplied course PDFs and `Assignment3_local_Gemma_scripts.zip`. No third-party application code was copied.

## Published skill

The advanced-option skill tap is public at `https://github.com/dhyanagni2001-commits/hermes-deadline-tracker`, commit `3d163f00cd0b7f8851257c55ad47d499fd188510`. A fresh Hermes install, install-time SAFE security verdict, audit, and fake-data run are preserved in `evidence/skill-install-transcript.txt`.
