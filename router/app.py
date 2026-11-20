"""OpenAI-compatible hybrid routing proxy used as a Hermes provider."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
import logging
import os
from pathlib import Path
import time
import uuid
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from .activity import ActivityJournal
from .health import LocalHealth
from .logging import emit
from .policy import RouterPolicy


logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(message)s")

LOCAL_BASE = os.getenv("A3_LOCAL_BASE_URL", "http://100.64.0.1:11434").rstrip("/")
LOCAL_MODEL = os.getenv("A3_LOCAL_MODEL", "gemma4-a3:e4b")
CLOUD_BASE = os.getenv("A3_CLOUD_BASE_URL", "https://integrate.api.nvidia.com/v1").rstrip("/")
CLOUD_MODEL = os.getenv("A3_CLOUD_MODEL", "nvidia/nemotron-3.5-lightning-30b-a3b")
CLOUD_FALLBACK_MODEL = os.getenv("A3_CLOUD_FALLBACK_MODEL", "").strip() or None
CLOUD_RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
SOCKS_PROXY = os.getenv("A3_LOCAL_SOCKS_PROXY", "socks5://127.0.0.1:1055")
HEALTH_INTERVAL = float(os.getenv("A3_HEALTH_INTERVAL_SECONDS", "20"))
LOCAL_TIMEOUT = float(os.getenv("A3_LOCAL_TIMEOUT_SECONDS", "180"))
CLOUD_TIMEOUT = float(os.getenv("A3_CLOUD_TIMEOUT_SECONDS", "120"))
ROUTER_KEY = os.getenv("A3_ROUTER_API_KEY", "")
HERMES_HOME = os.getenv("HERMES_HOME", "/var/lib/hermes")
FAIL_CLOSED_LOCAL_REASONS = frozenset({"privacy_sensitive", "privacy_sensitive_history", "rate_limited"})

health = LocalHealth()
activity = ActivityJournal(Path(HERMES_HOME) / "journal.jsonl")
policy = RouterPolicy(
    local_model=LOCAL_MODEL,
    cloud_model=CLOUD_MODEL,
    local_context_tokens=int(os.getenv("A3_LOCAL_CONTEXT_TOKENS", "65536")),
    simulate_429_file=os.path.join(HERMES_HOME, "SIMULATE_429"),
    cloud_fallback_model=CLOUD_FALLBACK_MODEL,
)
_cloud_cooldown_until = 0.0


def _cloud_cooling_down() -> bool:
    return time.monotonic() < _cloud_cooldown_until


def _start_cloud_cooldown(status: int | None, retry_after: str | None) -> float:
    """Remember a real provider rate limit / outage so later turns route around it."""
    global _cloud_cooldown_until
    seconds = 30.0
    if status == 429:
        try:
            seconds = float(retry_after) if retry_after else 60.0
        except ValueError:
            seconds = 60.0
    seconds = max(10.0, min(seconds, 300.0))
    _cloud_cooldown_until = max(_cloud_cooldown_until, time.monotonic() + seconds)
    return seconds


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


HELD_TEXT = (
    "I held this private request because the local model is unavailable. Nothing was sent to the cloud. "
    "Please retry when the local model is online."
)
HELD_HISTORY_TEXT = (
    "I held this request because an earlier message in this conversation was private and the local model "
    "is unavailable, so nothing was sent to the cloud. Start a new conversation (/new) for non-private "
    "questions, or retry when the local model is online."
)


def _held_response(request_id: str, model: str, reason: str = "") -> dict[str, Any]:
    return {
        "id": f"chatcmpl-{request_id}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [{"index": 0, "finish_reason": "stop", "message": {
            "role": "assistant",
            "content": HELD_HISTORY_TEXT if reason.startswith("privacy_sensitive_history") else HELD_TEXT,
        }}],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }


def _mark_local_unavailable(detail: str) -> None:
    snapshot, changed = health.update(False, detail)
    if changed:
        emit("local_health_change", "health", target="local", succeeded=False, reason=snapshot.detail)


def _held_transport_response(request_id: str, reason: str, *, stream: bool) -> Response:
    payload = _held_response(request_id, "a3-hybrid", reason)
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


async def _cloud_fallback(
    body: dict[str, Any], request_id: str, reason: str, *, model: str | None = None, fallback_reason: str | None = None,
) -> Response:
    cloud_key = os.getenv("NVIDIA_API_KEY", "")
    model = model or CLOUD_MODEL
    fallback_reason = fallback_reason or f"{reason}_local_failure"
    if not cloud_key:
        emit("route_fallback", request_id, target="cloud", reason="missing_cloud_key", succeeded=False)
        raise HTTPException(status_code=503, detail="cloud provider credential is not configured")
    payload = dict(body)
    payload["model"] = model
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {cloud_key}"}
    emit("route_fallback", request_id, target="cloud", reason=fallback_reason)
    emit("model_call", request_id, target="cloud", servedModel=model)
    started = time.monotonic()
    try:
        async with _client(local=False) as client:
            upstream_response = await client.post(f"{CLOUD_BASE}/chat/completions", json=payload, headers=headers)
    except httpx.HTTPError as exc:
        latency = round((time.monotonic() - started) * 1000)
        emit("route_result", request_id, target="cloud", reason=type(exc).__name__,
             servedModel=model, succeeded=False, latencyMs=latency)
        raise HTTPException(status_code=502, detail="cloud provider unavailable") from exc
    latency = round((time.monotonic() - started) * 1000)
    emit("route_result", request_id, target="cloud", reason=fallback_reason,
         servedModel=model, succeeded=upstream_response.is_success, latencyMs=latency)
    return Response(
        upstream_response.content,
        status_code=upstream_response.status_code,
        media_type=upstream_response.headers.get("content-type", "application/json"),
        headers={"x-a3-request-id": request_id, "x-a3-route": "cloud", "x-a3-reason": fallback_reason},
    )


async def _local_after_cloud_failure(body: dict[str, Any], request_id: str, reason: str) -> Response | None:
    """Serve a non-private turn from local Gemma after the cloud provider failed."""
    payload = dict(body)
    payload["model"] = LOCAL_MODEL
    payload.setdefault("reasoning_effort", "none")
    payload.setdefault("stream", False)
    emit("route_fallback", request_id, target="local", reason=reason)
    emit("model_call", request_id, target="local", servedModel=LOCAL_MODEL)
    started = time.monotonic()
    try:
        async with _client(local=True) as client:
            upstream_response = await client.post(f"{LOCAL_BASE}/v1/chat/completions", json=payload,
                                                  headers={"Content-Type": "application/json"})
    except httpx.HTTPError as exc:
        _mark_local_unavailable(type(exc).__name__)
        emit("route_result", request_id, target="local", reason=type(exc).__name__, servedModel=LOCAL_MODEL,
             succeeded=False, latencyMs=round((time.monotonic() - started) * 1000))
        return None
    emit("route_result", request_id, target="local", reason=reason, servedModel=LOCAL_MODEL,
         succeeded=upstream_response.is_success, latencyMs=round((time.monotonic() - started) * 1000))
    if not upstream_response.is_success:
        _mark_local_unavailable(f"upstream_http_{upstream_response.status_code}")
        return None
    return Response(upstream_response.content, status_code=upstream_response.status_code,
                    media_type=upstream_response.headers.get("content-type", "application/json"),
                    headers={"x-a3-request-id": request_id, "x-a3-route": "local", "x-a3-reason": reason})


async def _after_cloud_failure(
    body: dict[str, Any], request_id: str, decision: Any, failure: str, original: Response | None,
) -> Response:
    """Cloud turns are never private, so they may move to local Gemma or the second cloud model."""
    if health.get().available:
        served = await _local_after_cloud_failure(body, request_id, f"cloud_{failure}_local_fallback")
        if served is not None:
            return served
    if CLOUD_FALLBACK_MODEL and decision.model != CLOUD_FALLBACK_MODEL:
        return await _cloud_fallback(body, request_id, decision.reason, model=CLOUD_FALLBACK_MODEL,
                                     fallback_reason=f"cloud_{failure}_fallback_model")
    if original is not None:
        return original
    raise HTTPException(status_code=502, detail="cloud provider unavailable")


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
    if any(policy.private_turns(messages)):
        await check_local_once()
    decision = policy.decide(
        messages,
        local_available=health.get().available,
        auxiliary=x_a3_auxiliary == "true",
        cloud_rate_limited=_cloud_cooling_down(),
        has_tools=bool(body.get("tools")),
    )
    offered = sorted(
        str(tool.get("function", {}).get("name"))[:64]
        for tool in body.get("tools") or []
        if isinstance(tool, dict) and isinstance(tool.get("function"), dict)
    )
    emit(
        "route_decision", request_id, target=decision.target, reason=decision.reason, servedModel=decision.model,
        toolCount=len(offered), toolNames=",".join(offered)[:1500],
    )
    activity.record(messages, target=decision.target, reason=decision.reason, user_text=policy.last_user_text(messages))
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
                if decision.reason == "rate_limited" and CLOUD_FALLBACK_MODEL and not any(policy.private_turns(messages)):
                    return await _cloud_fallback(body, request_id, decision.reason, model=CLOUD_FALLBACK_MODEL)
                return _held_after_local_failure(request_id, decision.reason, stream=bool(body.get("stream")))
            return await _cloud_fallback(body, request_id, decision.reason)
        response_headers = {"x-a3-request-id": request_id, "x-a3-route": decision.target, "x-a3-reason": decision.reason}
        if not local and upstream_response.status_code in CLOUD_RETRY_STATUSES:
            _start_cloud_cooldown(upstream_response.status_code, upstream_response.headers.get("retry-after"))
            original = Response(upstream_response.content, status_code=upstream_response.status_code,
                                media_type=upstream_response.headers.get("content-type", "application/json"),
                                headers=response_headers)
            return await _after_cloud_failure(body, request_id, decision, str(upstream_response.status_code), original)
        return Response(upstream_response.content, status_code=upstream_response.status_code,
                        media_type=upstream_response.headers.get("content-type", "application/json"), headers=response_headers)
    except httpx.HTTPError as exc:
        latency = round((time.monotonic() - started) * 1000)
        emit("route_result", request_id, target=decision.target, reason=type(exc).__name__,
             servedModel=decision.model, succeeded=False, latencyMs=latency)
        if local:
            _mark_local_unavailable(type(exc).__name__)
            if decision.reason in FAIL_CLOSED_LOCAL_REASONS:
                if decision.reason == "rate_limited" and CLOUD_FALLBACK_MODEL and not any(policy.private_turns(messages)):
                    return await _cloud_fallback(body, request_id, decision.reason, model=CLOUD_FALLBACK_MODEL)
                return _held_after_local_failure(request_id, decision.reason, stream=bool(body.get("stream")))
            return await _cloud_fallback(body, request_id, decision.reason)
        _start_cloud_cooldown(None, None)
        return await _after_cloud_failure(body, request_id, decision, "transport", None)
