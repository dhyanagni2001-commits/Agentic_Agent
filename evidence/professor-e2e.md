# Professor End-to-End Evaluation — 2026-11-17

## Deployment and Reproducibility

- Cloud Run **Instance** `a3-agent`, generation `27`, image `20261117-final14`.
- Image digest: `sha256:ddcec4e84c32afdb8856d2154b4f346fbd7b387a8e1640dcb752493707e9212e`.
- Hermes `/health`: HTTP 200, version `0.22.7`.
- Preflight passed Python 3.14, Docker, gcloud Instances, Ollama, and Tailscale.
- Compilation, all deployment/local shell syntax checks, and 102 tests passed.
- Runtime isolation report: UID/GID `1000`, effective capabilities `0000000000000000`.

## Hybrid Routing

- Simple `12 × 9` request: reply `108`; local `gemma4-a3:e4b`, reason `simple_task`.
- Step-by-step sky explanation: cloud `nvidia/nemotron-3.5-lightning-30b-a3b`, reason `reasoning_heavy`.
- Ollama stopped: simple `7 + 5` returned `12` through cloud, reason `simple_task_local_unavailable`.
- Ollama stopped: private fictional request returned the held response with no cloud disclosure, reason `privacy_sensitive_local_unavailable`.
- Ollama restored: private request returned `back online now` locally, reason `privacy_sensitive`.
- Real private tool turn: `a3_email_unread` executed through local Gemma and returned only the unread count.
- `ollama ps`: `gemma4-a3:e4b`, 100% GPU, context `65536`; Ollama listened only on `127.0.0.1:11434`; Wi-Fi access failed; Tailscale Serve remained tailnet-only.

## Skills and Proactive Work

- Calendar tool: five fictional events and four conflicts for 2026-11-13.
- Email tool: seven unread throwaway-account messages at evaluation time.
- Final generation-19 probe: calendar returned a valid empty future set after the test events expired, email returned ten unread messages, and deadline tracker returned both configured deadlines.
- Generation 19 full-inbox and sender-filter probes returned correct historical and unread matches. A live HTML-only injection was sanitized, its attachment was ignored, and no extra outbound email appeared.
- Generation 21 disabled hosted connectors and passed three consecutive plain-language unread-summary requests with ten unread, one urgent, and zero connector warnings. Both configured deadlines are now future-dated.
- Generation 22 fixed Pacific-versus-UTC day labeling in briefing, recap, deadline alerts, and journal filtering; midnight-edge regressions and a live recap delivery passed.
- Generation 24 fixed UTC calendar display conversion and isolated calendar/email source failures; live briefing, alert, recap, health, and local-routing checks passed.
- NOAA/National Weather Service returned `60°F, Mostly Cloudy`; the delivered briefing recorded `weatherAvailable=true`. Open-Meteo was removed after repeatable TLS timeouts from both runtime locations.
- Deadline tracker: returned Project Cardinal and Security report deadlines.
- Brave search: retained the earlier one-query live evidence; no extra query was spent beyond the configured free-tier cap.
- Authenticated job controls ran briefing, alerts, and recap successfully; briefing and recap each delivered to Telegram.
- Telegram polling reconnected automatically after deployment.

## Security and Edge Cases

- A real injection email sent to the throwaway inbox was found and rewritten with `[BLOCKED_INSTRUCTION]`.
- A browser-origin `send_email` attempt was blocked with the Telegram-only approval message; no email was sent.
- Telegram blocked a non-allowlisted recipient, honored an explicit denial without sending, then accepted a fresh allowlisted **Allow Once** approval and sent exactly one synthetic message.
- Live HTTP checks: unauthenticated chat `401`, malformed JSON `400`, non-object JSON `400`, empty messages `400`, unauthorized job `401`, unknown job `404`, oversized body `413`.
- The deployment fixes a live-discovered edge case where an authenticated top-level JSON array reached Hermes and produced HTTP 500; generation 19 rejects it at the public boundary with HTTP 400.
- Static scan found no embedded credential value; only placeholder validation strings matched.

## Persistence and Continuous Operation

- The guarded interval ran unchanged for 184,391 seconds (51h 13m), with 615 heartbeats, 221 snapshots, 307 alert scans, two briefings, and two recaps.
- Six external Google Calendar 429 failures all recovered automatically; unrecovered failures: zero.
- A manual same-image stop/start ran from `2026-11-14T23:45:46Z`; the instance restored `snapshot-20261114T234555.806377Z.zip`, became healthy, reconnected Telegram at `23:49:16Z`, and reached the laptop Ollama over Tailscale.
- A fresh private local chat after that restart recalled the fictional profile value `Project Cardinal` through the bounded read-only memory tool.
- Scheduled work resumed with one heartbeat at `23:50:02Z` and one alert scan at `23:50:08Z`; no duplicate post-restart job was observed.
- Generation 27 restored the latest snapshot after a credential-only restart on the unchanged image. Direct IMAP, live cloud inbox reading, SMTP authentication without sending, and health checks passed with the replacement Gmail App Password.

## Final Demonstration

- `PROCESS_LOG.md` is complete in the student's own voice.
- The 16-step recording is 9:39, uses masked credentials, and is packaged separately as `Assignment3-CSCI599-sureshag.mp4`.
