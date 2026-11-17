# Local Validation — 2026-11-10

All timestamps are Pacific unless a tool emitted UTC.

## Toolchain

- Python: 3.14
- Docker client/server: 29.8.2 / 29.5.2 through Colima
- gcloud: 593.0.0 with `gcloud beta run instances deploy` available
- Ollama: 0.40.16
- Tailscale CLI/daemon: 1.104.5 (browser authentication pending at capture time)

## Container

Image `csci599-a3:local` built successfully from a 338 KB sanitized context.

Inside-image verification:

```text
Hermes Agent v0.22.7 (2026.9.24) · stable · local b200f5bc60e3
Python: 3.14.10
application-imports: OK
uid=1000(agent) gid=1000(agent)
```

## Local model isolation

```text
gemma4-a3:e4b  9.4 GB  100% GPU  CONTEXT 65536  mlx
127.0.0.1:11434 LISTEN
Wi-Fi address request: failed as required
```

Native cold request returned exactly `108`. Load duration was approximately 4.94 seconds and total duration approximately 6.99 seconds.

## Router integration

Prompt: assignment-prescribed multiplication test.

```text
HTTP 200
x-a3-route: local
x-a3-reason: simple_task
servedModel: gemma4-a3:e4b
response: 108
route_result latencyMs: 464
```

The router emitted `route_decision`, `model_call`, and `route_result` with one request ID. The structured records contained no prompt or response text.

## Automated validation

- Main suite: 31 passing on Python 3.14.
- Public skill suite: 3 passing.
- Hermes v0.22.7 Plugin Doctor: 6 tools and 1 hook registered successfully.
- Python compilation and shell syntax: passing.
