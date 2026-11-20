# Process Log

## AI Tools Used

* OpenAI Codex (GPT 5 family), November 9 to 17, 2026. I used it to write code, tests and docs, and to help me debug.
* Claude Code (Claude Opus 5.5), November 18 and 19, 2026. I used it to review the live system like a grader would, and to fix what it found.

The agent also uses two models at runtime: NVIDIA Nemotron 3.5 Lightning in the cloud and Gemma 4 E4B on my laptop. They did not write any code in this repo.

## Chronological Narrative

I started with the router and the public Hermes endpoint. I connected NVIDIA NIM for the cloud and Gemma through Ollama and Tailscale for local work. Routing was the hardest part. The router had to pick the right model and notice when Ollama was down. It also had to keep private prompts off the cloud and switch back when my laptop came back. I asked Codex to "implement all edge cases". Then I checked every routing path with live requests and the logs.

Next I built the assistant features. These were Gmail reading, approved email sending, the calendar, weather, web search and deadlines. I also built the morning briefing, meeting alerts, the evening recap, heartbeats and snapshots. I set up Cloud Run, Secret Manager, the storage bucket, Telegram and Tailscale myself. Email approval was tricky. One approval had to match one exact message and work only once.

Most of my debugging time went to outside systems. Calendar events showed on the wrong day because UTC and Pacific time got mixed. Gmail sometimes timed out and blocked other data. Alerts repeated until I added deduplication. I fixed each problem and wrote a test for it. Then I ran the agent for 51 hours straight. I also tested model outages and hostile emails.

On November 18 I asked Claude Code to "run end to end... think like prof and evaluate this". It found a shell tool that anyone could reach from chat. It also found a privacy leak in follow up messages. I fixed both before I recorded the video.

## Module Attribution

* `router/policy.py` and `router/app.py`: Codex wrote the first version of the routing policy and the proxy. I checked the rule order, the held private replies, provider failures and the log fields. Claude Code helped me add privacy checks over the whole conversation and logging of the offered tools.
* `router/activity.py`: Claude Code wrote this journal for the recap. I checked that it never saves prompt text.
* `plugins/a3/`: Codex wrote the first version of the tools, the approval hook and the security rules. I checked the approval rules and the fake data. Claude Code helped me make each approval unique and usable only once.
* `skills/`: Codex wrote the first version of the calendar, email, weather, web and deadline skills. I fixed the time zone and HTML email bugs that I found in live tests.
* `jobs/`: Codex wrote the first version of the scheduler, briefing, alerts and recap. Claude Code helped me rewrite the recap, add email summaries to the briefing and add a catch up window for missed jobs.
* `memory/state.py`: Codex wrote the first version of snapshot and restore. I checked the archive safety, the database backup and recall after a real restart.
* `deploy/`: Codex wrote the first version of the container and deploy scripts. I checked secrets, the unprivileged user, the bucket mount and Tailscale state. Claude Code helped me limit the tools on each platform.

I read the course scripts to learn the required behavior. I wrote my own versions instead of copying them.

## Verification and Human Work

* All 137 unit tests pass on Python 3.14. Every deploy script passes a syntax check.
* The 51 hour run used build final3. The submitted build is final26. It has the same code as final25, which I tested for hours. The only change is a higher web search limit. Both logs are in the evidence folder.

AI could not log in to my accounts, approve an email for me, make real time pass for the long run, or record the video. I did those things and checked the results myself.

## Verification narrative

I did not just run the code AI gave me. I wrote tests that attack each routing path. They also cover bad requests, prompt injection, approvals, replay and calendar edge cases. I traced real requests in Cloud Logging. I stopped Ollama to check that private work was held. I planted fake attacks in the test inbox. I restarted the instance and checked that its memory came back.

The November 18 review tested the live system and found these problems:

* **Critical:** the web chat could use the Hermes `terminal` tool. A test ran `id` as the agent. I limited the tools on each platform. The router now logs the nine tools it offers, which proves the fix.
* **Privacy:** a private message followed by a public question went to the cloud with the full history. Now privacy covers the whole conversation. I checked this live with Ollama on and off.
* **Approvals:** single use approval was claimed but not enforced on the live path. Now it is.
* **Recap and briefing:** the recap had no preview of tomorrow, and the briefing had no email summaries. A restart at the wrong minute could also skip them. I fixed all three.
* **Calendar and memory:** conflicts showed raw IDs, there was no week view, and memory recall was unreliable. I fixed all three.

A last check against the grading post showed that graders look for drafts in Gmail Drafts. My tool saved drafts to a file on the server instead. Now drafts go into Gmail Drafts, and they can never be sent from there. I checked it on the test account. Drafts went from 0 to 1, and Sent stayed at 12. Alerts now also land in the test inbox. Real NIM rate limits and server errors now fall back to Gemma or a second NIM model.

The final test of the deployed build found three more problems:

* The urgent email was 16th of 23 unread, but the tool read only the newest 10. It said nothing was urgent. Now it scans 50 messages and puts urgent mail first.
* My logs never showed the rate limit test. A Simulate 429 switch now shows `rate_limited` routing live.
* My own test with a huge request made Cloud Run restart the instance. I fixed it and sent the test five more times. It did not restart again.

## What I learned

AI wrote code fast, but it could not prove that my accounts, network or long run really worked. My unit tests passed while the live agent still had a shell tool I never asked for. Framework defaults are part of the attack surface. The only good check was to log what the model was really offered. I also learned that saving memory means saving the framework state too. An approval is only real if the code checks the person, the exact message, the time limit and single use.
