"""OpenAI-compatible hybrid routing proxy used as a Hermes provider."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
import logging
import os
import time
import uuid
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from .health import LocalHealth
from .logging import emit
from .policy import RouterPolicy


logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(message)s")

LOCAL_BASE = os.getenv("A3_LOCAL_BASE_URL", "http://100.64.0.1:11434").rstrip("/")
LOCAL_MODEL = os.getenv("A3_LOCAL_MODEL", "gemma4-a3:e4b")
CLOUD_BASE = os.getenv("A3_CLOUD_BASE_URL", "https://integrate.api.nvidia.com/v1").rstrip("/")
CLOUD_MODEL = os.getenv("A3_CLOUD_MODEL", "nvidia/nemotron-3.5-lightning-30b-a3b")
SOCKS_PROXY = os.getenv("A3_LOCAL_SOCKS_PROXY", "socks5://127.0.0.1:1055")
HEALTH_INTERVAL = float(os.getenv("A3_HEALTH_INTERVAL_SECONDS", "20"))
LOCAL_TIMEOUT = float(os.getenv("A3_LOCAL_TIMEOUT_SECONDS", "180"))
CLOUD_TIMEOUT = float(os.getenv("A3_CLOUD_TIMEOUT_SECONDS", "120"))
ROUTER_KEY = os.getenv("A3_ROUTER_API_KEY", "")
HERMES_HOME = os.getenv("HERMES_HOME", "/var/lib/hermes")
FAIL_CLOSED_LOCAL_REASONS = frozenset({"privacy_sensitive", "rate_limited"})

health = LocalHealth()
policy = RouterPolicy(
    local_model=LOCAL_MODEL,
    cloud_model=CLOUD_MODEL,
    local_context_tokens=int(os.getenv("A3_LOCAL_CONTEXT_TOKENS", "65536")),
    simulate_429_file=os.path.join(HERMES_HOME, "SIMULATE_429"),
)


def _client(*, local: bool) -> httpx.AsyncClient:
    if local:
        options: dict[str, Any] = {"timeout": LOCAL_TIMEOUT, "trust_env": False}
        if SOCKS_PROXY:
            options["proxy"] = SOCKS_PROXY
        return httpx.AsyncClient(**options)
    return httpx.AsyncClient(timeout=CLOUD_TIMEOUT, trust_env=False)


async def check_local_once() -> bool:
    try:
        async with _client(local=True) as client:
            response = await client.get(f"{LOCAL_BASE}/api/tags", timeout=3.0)
            response.raise_for_status()
            data = response.json()
            names = {item.get("name") for item in data.get("models", [])}
            available = LOCAL_MODEL in names or any(
                isinstance(name, str) and name.startswith(LOCAL_MODEL.split(":")[0]) for name in names
            )
            snapshot, changed = health.update(available, "model_present" if available else "model_missing")
    except Exception as exc:
        snapshot, changed = health.update(False, type(exc).__name__)
    if changed:
        emit("local_health_change", "health", target="local", succeeded=snapshot.available, reason=snapshot.detail)
    return snapshot.available


async def health_loop() -> None:
    while True:
        await check_local_once()
        await asyncio.sleep(HEALTH_INTERVAL)


@asynccontextmanager
async def lifespan(_: FastAPI):
    task = asyncio.create_task(health_loop())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="CSCI 599 A3 Hybrid Router", version="1.0.0", lifespan=lifespan)


def _held_response(request_id: str, model: str) -> dict[str, Any]:
    return {
        "id": f"chatcmpl-{request_id}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [{"index": 0, "finish_reason": "stop", "message": {
            "role": "assistant",
            "content": "I held this private request because the local model is unavailable. Nothing was sent to the cloud. Please retry when the local model is online.",
        }}],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }


def _mark_local_unavailable(detail: str) -> None:
    snapshot, changed = health.update(False, detail)
    if changed:
        emit("local_health_change", "health", target="local", succeeded=False, reason=snapshot.detail)


def _held_transport_response(request_id: str, reason: str, *, stream: bool) -> Response:
    payload = _held_response(request_id, "a3-hybrid")
    headers = {"x-a3-request-id": request_id, "x-a3-route": "held", "x-a3-reason": reason}
    if not stream:
        return JSONResponse(payload, headers=headers)
    content = payload["choices"][0]["message"]["content"]
    chunk_base = {
        "id": payload["id"],
        "object": "chat.completion.chunk",
        "created": payload["created"],
        "model": payload["model"],
    }
    content_chunk = {**chunk_base, "choices": [{"index": 0, "delta": {"role": "assistant", "content": content}, "finish_reason": None}]}
    finish_chunk = {**chunk_base, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}
    body = f"data: {json.dumps(content_chunk, separators=(',', ':'))}\n\ndata: {json.dumps(finish_chunk, separators=(',', ':'))}\n\ndata: [DONE]\n\n"
    return Response(body, media_type="text/event-stream", headers=headers)


def _held_after_local_failure(request_id: str, reason: str, *, stream: bool) -> Response:
    fallback_reason = f"{reason}_local_failure"
    emit("route_fallback", request_id, target="held", reason=fallback_reason, succeeded=True)
    emit("route_result", request_id, target="held", reason=fallback_reason, succeeded=True, latencyMs=0)
    return _held_transport_response(request_id, fallback_reason, stream=stream)


async def _cloud_fallback(body: dict[str, Any], request_id: str, reason: str) -> Response:
    cloud_key = os.getenv("NVIDIA_API_KEY", "")
    fallback_reason = f"{reason}_local_failure"
    if not cloud_key:
        emit("route_fallback", request_id, target="cloud", reason="missing_cloud_key", succeeded=False)
        raise HTTPException(status_code=503, detail="cloud provider credential is not configured")
    payload = dict(body)
    payload["model"] = CLOUD_MODEL
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {cloud_key}"}
    emit("route_fallback", request_id, target="cloud", reason=fallback_reason)
    emit("model_call", request_id, target="cloud", servedModel=CLOUD_MODEL)
    started = time.monotonic()
    try:
        async with _client(local=False) as client:
            upstream_response = await client.post(f"{CLOUD_BASE}/chat/completions", json=payload, headers=headers)
    except httpx.HTTPError as exc:
        latency = round((time.monotonic() - started) * 1000)
        emit("route_result", request_id, target="cloud", reason=type(exc).__name__,
             servedModel=CLOUD_MODEL, succeeded=False, latencyMs=latency)
        raise HTTPException(status_code=502, detail="cloud provider unavailable") from exc
    latency = round((time.monotonic() - started) * 1000)
    emit("route_result", request_id, target="cloud", reason=fallback_reason,
         servedModel=CLOUD_MODEL, succeeded=upstream_response.is_success, latencyMs=latency)
    return Response(
        upstream_response.content,
        status_code=upstream_response.status_code,
        media_type=upstream_response.headers.get("content-type", "application/json"),
        headers={"x-a3-request-id": request_id, "x-a3-route": "cloud", "x-a3-reason": fallback_reason},
    )


@app.get("/health")
async def health_endpoint() -> dict[str, Any]:
    local = health.get()
    return {"ok": True, "localAvailable": local.available, "localDetail": local.detail}


@app.get("/v1/models")
async def models() -> dict[str, Any]:
    return {"object": "list", "data": [{"id": "a3-hybrid", "object": "model", "owned_by": "student"}]}


@app.post("/v1/chat/completions")
async def chat_completions(
    request: Request,
    authorization: str | None = Header(default=None),
    x_a3_auxiliary: str | None = Header(default=None),
) -> Response:
    if ROUTER_KEY and authorization != f"Bearer {ROUTER_KEY}":
        raise HTTPException(status_code=401, detail="invalid router credential")
    try:
        body = await request.json()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="request body must be valid JSON") from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="request body must be a JSON object")
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages:
        raise HTTPException(status_code=400, detail="messages must be a non-empty list")
    if any(not isinstance(message, dict) or not isinstance(message.get("role"), str) for message in messages):
        raise HTTPException(status_code=400, detail="each message must be an object with a string role")
    if any(message.get("content") is not None and not isinstance(message.get("content"), (str, list)) for message in messages):
        raise HTTPException(status_code=400, detail="message content must be text, a content list, or null")
    request_id = uuid.uuid4().hex
    request_text = policy.last_user_text(messages)
    if policy.is_private(request_text):
        await check_local_once()
    decision = policy.decide(
        messages,
        local_available=health.get().available,
        auxiliary=x_a3_auxiliary == "true",
        has_tools=bool(body.get("tools")),
    )
    emit("route_decision", request_id, target=decision.target, reason=decision.reason, servedModel=decision.model)
    if decision.target == "held":
        emit("model_call", request_id, target="held", reason=decision.reason, succeeded=False)
        emit("route_result", request_id, target="held", reason=decision.reason, succeeded=True, latencyMs=0)
        return _held_transport_response(request_id, decision.reason, stream=bool(body.get("stream")))

    local = decision.target == "local"
    upstream = f"{LOCAL_BASE}/v1/chat/completions" if local else f"{CLOUD_BASE}/chat/completions"
    payload = dict(body)
    payload["model"] = decision.model
    if local:
        payload.setdefault("reasoning_effort", "none")
        payload.setdefault("stream", False)
    headers = {"Content-Type": "application/json"}
    if not local:
        cloud_key = os.getenv("NVIDIA_API_KEY", "")
        if not cloud_key:
            emit("model_call", request_id, target="cloud", servedModel=decision.model, succeeded=False, reason="missing_cloud_key")
            emit("route_result", request_id, target="cloud", servedModel=decision.model, succeeded=False, reason="missing_cloud_key")
            raise HTTPException(status_code=503, detail="cloud provider credential is not configured")
        headers["Authorization"] = f"Bearer {cloud_key}"

    started = time.monotonic()
    emit("model_call", request_id, target=decision.target, servedModel=decision.model)
    try:
        async with _client(local=local) as client:
            upstream_response = await client.post(upstream, json=payload, headers=headers)
        latency = round((time.monotonic() - started) * 1000)
        succeeded = upstream_response.is_success
        emit("route_result", request_id, target=decision.target, reason=decision.reason,
             servedModel=decision.model, succeeded=succeeded, latencyMs=latency)
        if local and not succeeded:
            _mark_local_unavailable(f"upstream_http_{upstream_response.status_code}")
            if decision.reason in FAIL_CLOSED_LOCAL_REASONS:
                return _held_after_local_failure(request_id, decision.reason, stream=bool(body.get("stream")))
            return await _cloud_fallback(body, request_id, decision.reason)
        response_headers = {"x-a3-request-id": request_id, "x-a3-route": decision.target, "x-a3-reason": decision.reason}
        return Response(upstream_response.content, status_code=upstream_response.status_code,
                        media_type=upstream_response.headers.get("content-type", "application/json"), headers=response_headers)
    except httpx.HTTPError as exc:
        latency = round((time.monotonic() - started) * 1000)
        emit("route_result", request_id, target=decision.target, reason=type(exc).__name__,
             servedModel=decision.model, succeeded=False, latencyMs=latency)
        if local:
            _mark_local_unavailable(type(exc).__name__)
            if decision.reason in FAIL_CLOSED_LOCAL_REASONS:
                return _held_after_local_failure(request_id, decision.reason, stream=bool(body.get("stream")))
            return await _cloud_fallback(body, request_id, decision.reason)
        raise HTTPException(status_code=502, detail=f"{decision.target} provider unavailable") from exc
