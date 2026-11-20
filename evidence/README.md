# Evidence Directory

Do not commit credentials, private iCalendar URLs, message bodies, API keys, or real personal data. Keep only fake-account and metadata evidence.

Sanitized artifacts present now:

- `instance-description.txt`: Cloud Run Instance, final image digest, size, bucket, URL, and health.
- `live-routing.json`: local/cloud/held/recovered decisions without prompts.
- `performance-benchmark.json`: raw full-turn cold/warm measurements.
- `live-skills.json`: live skill metadata without credentials or message bodies.
- `live-validation.md`: routing, isolation, scheduler, snapshot, and test summary.
- `skill-install-transcript.txt`: fresh tap add/install/security scan/run.
- `telegram-delivery.md`: sanitized user-confirmed command, deadline-alert, email-alert, and health-check deliveries.
- `professor-e2e.md`: final-image rubric-style live evaluation across routing, skills, jobs, security, recovery, and persistence.
- `48h-window.json`: immutable run metadata and passing final validation summary.
- `48h-lifecycle.json`: sanitized 51-hour lifecycle, job, recovery, and coverage evidence.
- `48h-lifecycle-raw.json`: full filtered Cloud Logging export retained for audit.

Submission evidence is complete: the process narrative was reviewed, Telegram human approval was demonstrated, and the 9:39 video captured routing, outage recovery, briefing, proactive alert, and recap behavior. Calendar/web source-level injection captures remain optional additions to the passing automated fixtures and real-inbox injection.

After the calendar prerequisites pass, start the immutable evidence window with `.venv/bin/python evidence/run_window.py start`. At or after `earliestValidEnd`, run `.venv/bin/python evidence/run_window.py finalize`. The finalizer refuses early completion, changed instance generations/images, heartbeat or snapshot gaps, failed jobs, or missing briefing/alert/recap executions.

`evidence/monitor_48h.py loop` observes the active interval every five minutes without repairing or changing runtime state. It checks cloud health, heartbeat freshness, immutable image/generation, Ollama loopback, Tailscale/Serve, and `caffeinate`; three consecutive failures create `48h-monitor-alert.json` and a macOS notification.

The completed run used the `com.assignment3.monitor48h` macOS LaunchAgent from `evidence/com.assignment3.monitor48h.plist`, so the observer restarted if its process exited. It intentionally did not restart or redeploy the assignment runtime because doing so could have invalidated the measured interval.

Published skill: `https://github.com/dhyanagni2001-commits/hermes-deadline-tracker` at commit `3d163f00cd0b7f8851257c55ad47d499fd188510`.

## Laptop-side monitor logs

`48h-monitor.jsonl` (51-hour window, build `final3`) and `final25-monitor.jsonl` (submitted build) are records from a 5-minute laptop monitor. It checks cloud health, Ollama, Tailscale, caffeinate, an unchanged instance, and heartbeat freshness. The monitor only observes; the authoritative evidence is the Cloud Logging export (`48h-lifecycle*.json`, `final25-lifecycle.json`).

In `48h-monitor.jsonl`, 421 of 608 checks passed. Every non-pass is accounted for:
- **176:** the laptop's `gcloud` login expired (Google reauthentication), so the monitor could not read the instance description. This is not an agent failure. `monitor_build.py` now records it as "unavailable".
- **9:** HTTP 500/502/503 within 1.3 min of one of the 16 planned 3-hour clean restarts. These are expected while the instance restarts. Restarts are disabled on the submitted build.
- **1:** a single read timeout at 2026-11-13T05:11Z; the next check passed.
- **1:** at 2026-11-14T23:01Z, after the window ended at 22:55Z.
