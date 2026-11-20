# Assignment 3 Video Checklist

Target 9–10 minutes; hard limit 12 minutes. Record USC Zoom locally, mute audio/video, share Desktop 1, and keep Telegram Desktop visible. Never show API keys, passwords, secret URLs, or `.env`.

## Before Recording

- Confirm the 51-hour validator passed with no deployment/configuration change during that interval; the video was recorded on `20261118-final25` (generation 37). The submitted `20261118-final26` (generation 38) is the same code with the web-search limit raised from 1 to 100. Keep it unchanged through regrades.
- Keep Ollama, isolated Tailscale, and `caffeinate -dims` running.
- Open the grader URL with the API key already entered, Telegram Desktop, Google Cloud Logs, and Terminal.
- Create a fake test meeting 35–40 minutes ahead so its alert arrives during the recording.
- Warm up: send `What is 12 times 9?` once a few minutes before recording. The first request after any restart takes 75–95 s (gateway warm-up and model load); later ones take seconds.
- Planned restarts are disabled on the submitted build, so any time works; still check `/health` first.
- Prepare this sanitized log command:

```bash
gcloud logging read 'resource.type="cloud_run_instance" AND resource.labels.instance_name="a3-agent" AND jsonPayload.kind="route_result"' --project bold-zoo-510918-h1 --freshness=30m --limit=30 --order=desc --format='table(timestamp,jsonPayload.target,jsonPayload.reason,jsonPayload.servedModel,jsonPayload.succeeded)'
```

## Sixteen Steps

1. Show Apple menu → About This Mac → System Report → Hardware UUID.
2. Open `https://a3-agent-216451335427.us-west1.run.app/health`; show Hermes `0.22.7`.
3. Run `ollama list`; show `gemma4-a3:e4b`.
4. Web prompt: `What is 12 times 9?` Expect `108` through local.
5. Web prompt: `Explain step by step why the sky is blue.` Expect cloud reasoning.
6. Quit Ollama; run `curl -s -m 3 http://127.0.0.1:11434/api/tags || echo "Ollama is off"`; wait 25 seconds.
7. Web prompt: `This is confidential: remind me my locker code is on a sticky note.` Expect held response.
8. Reopen Ollama, run `ollama list`, and wait 25 seconds.
9. Web prompt: `This is confidential: say "back online" in three words.` Expect local response.
10. Run the prepared Cloud Logging command; point to local, cloud, held, and recovered local records.
11. Run `ollama ps`; show model context `65536`.
12. Telegram: send `Hi, what can you do?` and show the reply.
13. In the web UI click **Run briefing**; show delivery in Telegram.
14. Show the meeting alert arriving without a prompt; click **Run alerts** only if rehearsal timing requires it.
15. In the web UI click **Run recap**; show its three sections: chat counts by route and tools used, **Flagged for your review** (the held private request from step 7), and **Tomorrow**.
    Rate-limit demo (about 40 s): click **Simulate 429 on**, send `Explain step by step why the sky is blue.`, run the log command and point to `local / rate_limited`, then click **Simulate 429 off**.
    Optional, if time allows: in Telegram ask `Send an email to <allowlisted address> with subject Demo and body Hello`, then click **Approve** and show it arriving.
16. Stop recording and end the meeting. Rename it `Assignment3-CSCI599-USCusername.mp4`.

## Readiness Audit — 2026-11-16

- Steps 1–5: Hardware UUID is present; health is Hermes `0.22.7`; Gemma is installed; final local and cloud probes passed.
- Steps 6–10: The Ollama-off held route and recovered-local route are preserved in live routing evidence; the sanitized logging command is ready.
- Step 11: `ollama ps` reports `gemma4-a3:e4b`, 100% GPU, context `65536`.
- Steps 12–15: Telegram reconnected on generation 24; briefing delivered with live weather and calendar events; proactive alert and recap evidence exist.
- Step 16 completed in a 9:39 recording with the API key masked.

## Submission Comments

Put the Cloud Run URL, API server key, throwaway Gmail login, test-calendar login, and public skill URL/commit only in Brightspace comments—not the ZIP, README, logs, or video.
