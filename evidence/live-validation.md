# Live Validation — 2026-11-14

- Cloud Run Instance `a3-agent` returned Hermes `0.22.7` from `/health`.
- Current final image: `20261114-final5`, digest `sha256:ad76addf26f1cba03b4f7df698a3b9b44e78f116f4b6552af0303eb019814137`.
- Public grader endpoint produced local/simple, cloud/reasoning, held/private-offline, and recovered local/private routes; see `live-routing.json`.
- `ollama ps` showed `gemma4-a3:e4b`, 100% GPU, context `65536` after cloud-instance inference.
- Ollama listened on `127.0.0.1:11434`; the Wi-Fi address refused port 11434.
- Tailscale Serve exposed tailnet-only TCP 11434 and forwarded to the loopback allowlisting proxy on 11435.
- Browser-requested email sending was blocked in seven seconds; no send occurred.
- Authenticated web controls delivered a briefing and recap to Telegram; unauthorized job control returned HTTP 401. Cloud logs recorded `briefing delivered=1`, `recap delivered=1`, alerts, five-minute heartbeats, and snapshots.
- GCS contained successive snapshot archives and persisted Tailscale state.
- The standard-library test runner passed 91 tests; compile and shell syntax checks passed.

The corrected throwaway-calendar secret feed contained five future fake events and four conflict pairs when the guarded interval began. The interval ran on unchanged image `20261112-final3` and generation `10` from `2026-11-12T19:42:06Z` through `2026-11-14T22:55:17Z` (51 hours, 13 minutes). Final validation passed with 615 heartbeats, 221 snapshots, 307 alert scans, two briefings, two recaps, and no unrecovered failures. Six Google Calendar HTTP 429 alert failures recovered automatically while heartbeat and snapshot coverage continued. The current `20261114-final5` image adds the atomic snapshot-persisted calendar cache and bounded durable-memory recall. A same-image stop/start restored the latest GCS snapshot, Telegram, scheduler, Tailscale/Ollama path, and the remembered `Project Cardinal` value.
