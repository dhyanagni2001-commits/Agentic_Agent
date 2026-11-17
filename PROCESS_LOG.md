# Process Log

## AI tools

- OpenAI Codex coding agent, GPT-5 family, used 2026-11-09 through 2026-11-14.
- Local Gemma 4 E4B and NVIDIA Nemotron 3.5 Lightning were used only as runtime test models; neither generated repository code.
- No AI-generated result is accepted as evidence without executable tests or an external trace.

## Chronological narrative (student review required; 238 words)

I began by reading the assignment description, setup recommendations, local Gemma instructions, deployment reference, video instructions, and supplied Hermes scripts. My initial prompt was: “Implement end to end. This is an assignment. Implement all edge cases. Evaluate as professor how they evaluate.” I asked Codex to use the rubric as the implementation contract rather than build only a chat demo.

The first implementation pass created a deterministic hybrid router, local health monitor, OpenAI-compatible proxy, and structured logs. Codex scaffolded `router/`; I reviewed the rule order against the rubric and retained the held policy for private work when Ollama is unavailable. The next pass created the email authorization state machine. I specifically verified recipient allowlisting, web/scheduler denial, human identity, payload binding, expiration, and replay prevention.

Codex then drafted the calendar, read-only email, Brave search, deadline tracker, proactive jobs, journal, and snapshot modules. I validated risky boundaries with adversarial tests: three prompt injections, deadline path traversal, malicious snapshot members, duplicate alerts, approval mutation, and every routing branch. The first test run exposed a Python-version compatibility issue with dataclass slots on the system Python; I removed that optional optimization and reran the suite successfully. I then installed the project in Python 3.14, matching the deployment interpreter.

I verified the work with unit/API tests, bytecode compilation, shell syntax checks, live provider requests, and outage recovery through the public endpoint. I authorized the test accounts myself and completed a validated 51-hour run. AI could not accept calendar invitations, perform my human approval click, record the video, or honestly manufacture elapsed-time evidence. I kept those human-only requirements explicit in `evidence/RUNBOOK.md`.

## Module attribution

- `router/policy.py` and `router/app.py`: hybrid policy and OpenAI-compatible proxy scaffolded by OpenAI Codex; rule ordering, privacy behavior, provider failures, and log fields reviewed by the student.
- `plugins/a3/__init__.py` and `skills/`: tool registration and skill implementations scaffolded by OpenAI Codex; approval invariants, provider boundaries, path restrictions, and fake-data behavior reviewed by the student.
- `jobs/runner.py`, `jobs/scheduler.py`, and `jobs/alerts.py`: proactive scheduling scaffolded by OpenAI Codex; run times, deduplication, and recovery behavior reviewed against live logs by the student.
- `memory/state.py`: snapshot and restore scaffolded by OpenAI Codex; archive containment, SQLite backup, atomic writes, and real restart recall reviewed by the student.
- `deploy/`: container and Cloud Run Instance scripts scaffolded by OpenAI Codex; Secret Manager use, non-root runtime, GCS mount, Tailscale state, and current CLI behavior reviewed by the student.

Course-provided scripts were consulted for required behavior; this repository's implementations were rewritten rather than copied verbatim.

## Verification record

- `.venv/bin/pytest -q -W error::ResourceWarning`: 97 passing on Python 3.14.
- `.venv/bin/python -m compileall -q router plugins skills jobs memory deploy tests evidence`: PASS.
- Shell syntax for every `deploy/*.sh` and `local/*.sh`: PASS.
- Current Cloud Run Instance image: `20261117-final11`, generation `21`, digest `sha256:f49ef01b8827cfa449d3c7e5cf76fb715b328df5242bc3e51fd36446095a10bf`.
- Validated 51-hour image: `20261112-final3`, digest `sha256:0bf660fbee0f61666699c5aaa070d4900d136fa5ee16c10f6a34f1e07938817d`.
- Real local, cloud, held, and recovered-local probes: `evidence/live-routing.json`.
- Live skills/scheduler validation: `evidence/live-skills.json` and `evidence/live-validation.md`.
- The complete validated lifecycle export is in `evidence/48h-lifecycle.json`; the filtered raw audit export is in `evidence/48h-lifecycle-raw.json`.

## Verification narrative

I did more than run the generated code. I wrote adversarial tests for every routing branch, malformed and oversized HTTP requests, prompt injection, approval identity and payload binding, replay, calendar edge cases, concurrent deduplication, and malicious snapshot paths. I also traced real requests through the public endpoint and Cloud Logging, stopped Ollama to verify cloud fallback and private-task holding, planted an injection in the throwaway inbox, and performed a same-image cloud stop/start that restored GCS state, Telegram, scheduling, Tailscale, local inference, and the remembered project value.

The final professor-style pass found one additional public-boundary defect: an authenticated top-level JSON array caused Hermes to raise an internal error. I added request-shape validation and a regression test, deployed generation 16, and verified that malformed JSON and non-object JSON now fail with HTTP 400 while valid local, cloud, private, calendar, email, and deadline requests still work.

A deeper inbox/weather rehearsal found two more operational gaps. The original email tool could inspect only unread mail and ignored HTML-only bodies, while Open-Meteo repeatedly timed out during TLS setup from both the Mac and cloud instance. I added bounded full-inbox and exact-sender search, visible-text extraction for HTML-only messages, HTML attachment isolation, and IMAP-filter validation. A live synthetic HTML injection was neutralized without changing the Sent count. I replaced the unavailable weather provider with the keyless NOAA/National Weather Service API; the cloud weather tool and delivered briefing both returned live weather, with `weatherAvailable=true` in structured logs.

The final video rehearsal found that Hermes could still choose its unconfigured hosted Gmail connector for a natural-language inbox request. I disabled hosted connectors in Hermes configuration, made `a3_email_unread` the authoritative profile rule, and added explicit `messageCount`, `urgentCount`, and `priority` output. Three consecutive live requests using only “Summarize my unread emails” returned ten unread messages and one urgent message, with zero connector warnings. I also moved the two synthetic deadlines to November 20 and 22 and made the managed profile/deadline files refresh on deployment.

## What I learned

AI could draft implementation quickly, but it could not prove that the external accounts, network path, or long-running deployment actually worked. I had to authorize the test services, distinguish a Cloud Run Instance from a service, inspect real provider failures, and preserve honest 51-hour evidence rather than treating unit tests as operational proof. I also learned that persistence must include framework state and identity—not just a user memory file—and that a human approval claim is only credible when identity, exact payload, expiration, and one-time consumption are enforced together.
