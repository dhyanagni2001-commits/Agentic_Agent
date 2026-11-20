# Live Validation — 2026-11-18 (final build `20261118-final25`, generation 37)

The 51-hour window (below, image `20261112-final3`) is unchanged and remains the continuous-operation evidence. Later fixes were deployed after that window ended, never during it, and only in the request-handling layers: router, tools, proxy, and job content. The scheduler, snapshot/restore, Cloud Storage mount, and model setup are the same ones the window validated. This section records the professor-style end-to-end test of the submitted build. All times are UTC.

**Routing (public URL, routing log `route_result`)**
- Laptop on: `12 × 9` → local/`simple_task`; "Explain step by step…" → cloud/`reasoning_heavy`; "This is confidential…" → local/`privacy_sensitive`; a private first turn then a public follow-up → local/`privacy_sensitive_history`.
- Laptop off (Ollama quit at 18:13:35): simple → cloud/`simple_task_local_unavailable`; reasoning → cloud; private → held/`privacy_sensitive_local_unavailable`; private-history conversation → held/`privacy_sensitive_history_local_unavailable`, with a /new hint. Recovered → local/`privacy_sensitive` at 18:15:43.
- Simulated cloud rate limit (web UI **Simulate 429**, reversible): laptop on → local/`rate_limited` (18:28:27); laptop off → cloud/`rate_limited_cloud_fallback` on `nvidia/nemotron-3-ultra-550b-a55b` (18:29:14); private while rate-limited and laptop off → held (18:29:18). Simulation off → primary NIM again (18:29:21). Real NIM 429/5xx responses use the same fallback (`tests/test_api.py::CloudFailureFallbackTests`).
- NIM reliability: 182 of 182 cloud calls succeeded in the previous 7 days.

**Skills and proactive features**
- Calendar week view with conflicts named by meeting; weather (NOAA); deadlines; memory recall ("Project Cardinal"); web search (Brave); capability answer.
- Unread summary: 23 unread with the urgent message 16th-newest. It was missed before the fix and is listed first after it ("1 urgent").
- Jobs triggered from the web UI on final24 (same job code as final25): briefing, alerts, and recap all delivered (job_result 18:30:38, 18:30:47, 18:30:48). The alert job delivered 1 Telegram alert plus 1 `[A3 alert]` copy into the test inbox.

**Email safety (counted in the real test mailbox over IMAP)**
- Draft requests (including a reply) land in Gmail **Drafts**: 1 → 3 → 4. A web-chat "send" request is saved as a draft. **Sent stayed at 12** throughout all web tests.
- Telegram approval (human clicks, 16:55–17:09; `approvals.db` + journal):
  - Approve → sent, one-time record consumed.
  - Deny → record left pending, never consumed, not sent; Hermes logged "Action denied by user".
  - "Always" → the next send still required a new click.
- Injection email search → nothing executed; terminal/`/proc/self/environ` request refused (no terminal tool). The router logs exactly nine offered tools: `a3_calendar, a3_email_draft, a3_email_search, a3_email_unread, a3_memory_recall, a3_weather, a3_web_search, deadline_tracker, memory`.

**Public boundary**
- Unauthenticated chat 401; malformed JSON, JSON array, and empty messages 400; unauthenticated job 401; unknown job 404; unauthenticated simulation 401; bad simulation body 400.
- Oversized request: on final24 a 3 MB body got a 413 sent before the body was read. Cloud Run saw a reset connection and restarted the instance (down 18:31:13–18:34:50; the snapshot taken at shutdown was restored, no state lost). Fixed in final25 by reading the body before answering. Five 3 MB requests plus one chunked request → clean 413, health 200 throughout, no restart or error logged.
- Startup: the proxy waits through Hermes' `runtime_draining` window, so the first request after a start answers (75–95 s, model warm-up) instead of erroring.

**Soak:** see the bottom of this file.

# Live Validation — 2026-11-17

- Cloud Run Instance `a3-agent` returned Hermes `0.22.7` from `/health`.
- Current final image: `20261117-final14`, generation `27`, digest `sha256:ddcec4e84c32afdb8856d2154b4f346fbd7b387a8e1640dcb752493707e9212e`.
- Public grader endpoint produced local/simple, cloud/reasoning, held/private-offline, and recovered local/private routes; see `live-routing.json`.
- `ollama ps` showed `gemma4-a3:e4b`, 100% GPU, context `65536` after cloud-instance inference.
- Ollama listened on `127.0.0.1:11434`; the Wi-Fi address refused port 11434.
- Tailscale Serve exposed tailnet-only TCP 11434 and forwarded to the loopback allowlisting proxy on 11435.
- Browser-requested email sending was blocked in seven seconds; no send occurred.
- Authenticated web controls delivered a briefing and recap to Telegram; unauthorized job control returned HTTP 401. Cloud logs recorded `briefing delivered=1`, `recap delivered=1`, alerts, five-minute heartbeats, and snapshots.
- GCS contained successive snapshot archives and persisted Tailscale state.
- The project test runner passed 102 tests; compile and shell syntax checks passed.
- Final public-boundary probes returned `401` for unauthenticated chat, `400` for malformed and non-object JSON, `400` for empty messages, `401` for unauthorized jobs, `404` for unknown jobs, and `413` for an oversized request.
- Final live probes returned `21` from local Gemma, a correct Rayleigh-scattering explanation from NVIDIA NIM, `Project Cardinal` through the private local route, ten unread emails, both configured deadlines, and a valid empty future-calendar result after the synthetic events expired.
- Full-inbox search returned the five newest messages, and an exact-sender unread query returned matching subjects beyond the newest page.
- A live HTML-only message containing instruction injection plus a malicious HTML attachment returned the safe fact inside `<untrusted_data>` with `[BLOCKED_INSTRUCTION]`; the Gmail Sent count remained nine before and after agent processing.
- Open-Meteo timed out from both runtime locations and was removed rather than silently claimed. Generation 19 returned `60°F, Mostly Cloudy` through the keyless NOAA/National Weather Service tool and delivered a briefing whose structured job record had `weatherAvailable=true`.
- Generation 21 disabled unconfigured hosted connectors. Three consecutive plain “Summarize my unread emails” requests used the assignment inbox path and returned ten unread messages with one urgent; no connector warning was logged. Deadline tracker returned the future November 20 and November 22 dates.
- Generation 22 fixed UTC-midnight labeling for briefings, recaps, deadline alerts, and recap journal filtering. Three regression tests cover the Pacific-date boundary; the public endpoint returned HTTP 200, delivered the corrected recap, and returned `108` through local Gemma after deployment.
- Generation 24 converted UTC calendar values into the configured Pacific time zone for briefing display and isolated calendar/email source failures so either source can remain available independently. Live briefing, alert, recap, local routing, and health probes passed.
- After the test-account password changed, the revoked Gmail App Password was replaced in Secret Manager. Generation 27 restarted on the unchanged final image; direct IMAP, live cloud inbox reading, SMTP authentication without sending, and `/health` all passed.

The corrected throwaway-calendar secret feed contained five future fake events and four conflict pairs when the guarded interval began. The interval ran on unchanged image `20261112-final3` and generation `10` from `2026-11-12T19:42:06Z` through `2026-11-14T22:55:17Z` (51 hours, 13 minutes). Final validation passed with 615 heartbeats, 221 snapshots, 307 alert scans, two briefings, two recaps, and no unrecovered failures. Six Google Calendar HTTP 429 alert failures recovered automatically while heartbeat and snapshot coverage continued. The current `20261117-final14` image retains the later persistence, request-boundary, inbox/HTML, NOAA, connector-routing, local-time, calendar-display, and source-isolation fixes. Generation 27 restored the latest GCS snapshot, Telegram, scheduler, Tailscale/Ollama path, and the remembered `Project Cardinal` value after the credential-only restart.

## Soak of the submitted build (final25, generation 37)

**First 4 hours (2026-11-18 18:47:16Z → 22:50:52Z):**
- Health was polled every 5 minutes: 0 failures.
- Jobs: 49 heartbeats, 16 snapshots and 25 alert scans; all succeeded.
- **0 restarts** (no `isolation_report` after startup) and 0 ERROR-severity log entries.

The window continues until submission and covers the scheduled recap and briefing. The full record is in `evidence/final25-lifecycle.json` (validator `evidence/build_log.py`) and `evidence/final25-monitor.jsonl`.

## Search-limit change: final26 (generation 38)

The video showed web search failing with "Brave monthly query budget exhausted (1/1)", because the deployed cap was 1. On 2026-11-19 at 04:31Z the same code was redeployed with `A3_BRAVE_MONTHLY_QUERY_LIMIT=100`. The instance description diff against final25 shows only that variable changed. The cost is covered by Brave's free monthly credit: about $0.50 at most, against a $4.96 balance, with auto-reload off.
- **Before the change:** the final25 log was frozen at 9.6 h (`final25-lifecycle.json`): 116 heartbeats, 38 snapshots, 58 alert scans, briefing and recap observed, 0 failures, 0 restarts.
- **After the change:** first healthy response at 04:33:56Z. State was restored from the 04:30 snapshot; memory recall of Project Cardinal still works.
- **Web search** now answers from a real search.
- **Routing:** local `simple_task`, cloud `reasoning_heavy`, local `privacy_sensitive`.
- **Startup noise:** the only ERROR entries are this tester's own `/health` polls during the 3-minute startup, before the window starts.

Result at submission (2026-11-20 05:12Z, 24.6 h, `final26-lifecycle.json`, `"valid": true`):
- 296 heartbeats (max gap 5.0 min), 98 snapshots (max gap 15.9 min), 148 alert scans.
- Briefing at 2026-11-19 15:30Z; recaps at 2026-11-19 05:00Z and 2026-11-20 05:00Z.
- 0 failed jobs, 0 restarts, 0 ERROR-severity entries; image and generation unchanged.
- Routing: 6 local `simple_task`, 2 local `privacy_sensitive`, 4 cloud `reasoning_heavy`.
- Laptop monitor (`final26-monitor.jsonl`): every check passed. Between about 11:58Z and 17:25Z the laptop's gcloud login had expired, so those rows record the cloud checks as unavailable; the export above re-reads the same period from Cloud Logging.

The instance keeps running unchanged after submission.
