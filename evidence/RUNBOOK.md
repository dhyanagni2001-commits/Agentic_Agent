# Final Evidence Runbook

## Before the clock

- [x] Replace all `.env.example` placeholders outside git and create every Secret Manager value.
- [x] Verify current Hermes tag/hook/provider configuration against the installed v0.22.7 code.
- [x] Verify the NIM model appears live and completes a real cloud request.
- [x] Verify `ollama ps` shows `gemma4-a3:e4b` with context 65536 after a real proxied cloud-instance request.
- [x] Prove Ollama works on loopback and fails on Wi-Fi IP; save Tailscale Serve metadata.
- [x] Prove laptop off: simple request uses cloud; private request is held; local recovers automatically.
- [x] Create/remove `$HERMES_HOME/SIMULATE_429` and preserve both routing outcomes.
- [x] Exercise all four skills with current fake data.
- [x] Prove web and scheduled email sends block; prove Telegram approval, allowlist, mutation denial, and replay denial.
- [ ] Run all three injection attacks in their real sources.
- [x] Teach a fake fact, snapshot, stop/start, and recall it in a new chat.
- [x] Run briefing, alerts, recap, heartbeat, and snapshot; verify no duplicates after restart.
- [x] Perform a 51-hour guarded soak and recover every observed external-provider failure.

## Continuous run

- [x] Record exact UTC start timestamp, image tag/digest, model IDs, config hash, and test commit.
- [x] Make no redeploys or configuration/model changes for 48 hours.
- [x] Confirm five-minute heartbeat coverage and snapshot coverage across the entire interval.
- [x] Confirm automatic three-hour clean restarts restore Telegram, scheduler, state, and Tailscale without duplicate jobs.
- [x] Record every outage/recovery and verify local inference periodically, not only health status.
- [x] Record exact UTC end timestamp at or after 48 continuous hours.
- [x] Export the full interval immediately and sanitize it.

## Submission

- [x] Fill real performance measurements and analysis.
- [ ] Personalize the process narrative in the student's own voice.
- [x] Publish deadline tracker as a public Hermes skill tap; save URL, commit, and fresh-install transcript.
- [ ] Rehearse and record all 16 video steps in under 12 minutes without exposing secrets.
- [ ] Put URL, API key, throwaway credentials, and skill commit only in Brightspace comments.
- [ ] Keep the instance unchanged and reauthorize expiring Google credentials through regrade close.
