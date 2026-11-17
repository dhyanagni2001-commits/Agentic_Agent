# Performance Report

Measurements were taken on 2026-11-12 through the public Cloud Run Instance URL, including the web proxy, Hermes, hybrid router, provider call, and final response. Local model: `gemma4-a3:e4b`, context 65536, `reasoning_effort: none`. Cloud model: `nvidia/nemotron-3.5-lightning-30b-a3b` through NVIDIA NIM.

| Task type | Verified route / reason | Cold latency | Warm latency (median of 5) | Quality | Observed model cost |
|---|---|---:|---:|---|---:|
| Simple Q&A: 12 × 9 | local / `simple_task` | 6.267 s | 0.604 s | 5/5 returned exactly `108` | $0 local |
| Private summarization | local / `privacy_sensitive` | 8.877 s | 2.964 s | 5/5 retained the fake fact without cloud disclosure | $0 local |
| Multi-step planning | cloud / `reasoning_heavy` | 6.292 s first post-deploy call | 6.924 s | 5/5 returned a coherent three-step plan with rationale | $0 charged during this developer-tier test; quota-limited |

Warm ranges were 0.501–1.426 s, 1.692–3.595 s, and 5.303–10.924 s respectively. Cold local measurements followed `ollama stop gemma4-a3:e4b`. The cloud provider cannot be unloaded by the client, so its cold value is the first matching request after deployment rather than a controlled model unload.

## Routing Assessment

The simple route is justified because Gemma was exact, fastest when warm, private, and free. Private summarization must remain local even though it is slower; with Tailscale Serve disabled, the same request was held with `privacy_sensitive_local_unavailable` and no cloud model call. Multi-step planning was routed to NIM because the explicit planning/reasoning request benefited from a longer structured answer. When local inference failed, non-private simple work fell back to cloud while private work remained held.

Sanitized request IDs, models, reasons, success values, and provider latencies are in `evidence/live-routing.json`. Raw full-turn benchmark values are in `evidence/performance-benchmark.json`. Logs intentionally contain no prompt or response text.
