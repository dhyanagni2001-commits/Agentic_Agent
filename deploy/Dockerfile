FROM tailscale/tailscale:stable AS tailscale
FROM python:3.14-slim

ARG HERMES_VERSION=v0.22.7
RUN apt-get update && apt-get install -y --no-install-recommends git curl ca-certificates procps && rm -rf /var/lib/apt/lists/*
COPY --from=tailscale /usr/local/bin/tailscaled /usr/local/bin/tailscaled
COPY --from=tailscale /usr/local/bin/tailscale /usr/local/bin/tailscale
RUN pip install --no-cache-dir uv && git clone --depth 1 --branch "$HERMES_VERSION" https://github.com/NousResearch/hermes-agent.git /opt/hermes && cd /opt/hermes && uv sync --frozen --extra messaging

WORKDIR /app
COPY . /app
RUN pip install --no-cache-dir . && uv pip install --python /opt/hermes/.venv/bin/python /app && chmod +x /app/deploy/*.sh /app/local/*.sh && useradd --create-home --uid 1000 --shell /usr/sbin/nologin agent && mkdir -p /var/lib/hermes && chown -R agent:agent /app /var/lib/hermes /opt/hermes
USER 1000:1000
ENV PYTHONUNBUFFERED=1 HERMES_HOME=/var/lib/hermes PORT=8080 HERMES_PORT=8081 ROUTER_PORT=8082
EXPOSE 8080
ENTRYPOINT ["/app/deploy/start-agent.sh"]
