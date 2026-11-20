#!/usr/bin/env python3
"""Small authenticated-key browser UI and reverse proxy to Hermes."""

from __future__ import annotations

import http.server
import hmac
import json
import time
import io
import os
import subprocess
import sys
import threading
import urllib.error
import urllib.request


PORT = int(os.getenv("PORT", "8080"))
STARTUP_RETRIES = 15
BACKEND = f"http://127.0.0.1:{int(os.getenv('HERMES_PORT', '8081'))}"
MAX_BODY = 1_000_000
DRAIN_LIMIT = 32 * 1024 * 1024
RUNNABLE_JOBS = frozenset({"briefing", "alerts", "recap"})
JOB_LOCK = threading.Lock()
HTML = b"""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'>
<title>Hermes A3</title><style>body{font:16px system-ui;max-width:760px;margin:2rem auto;padding:0 1rem}textarea,input{width:100%;padding:.7rem;margin:.4rem 0;box-sizing:border-box}button{padding:.7rem 1.2rem}pre{white-space:pre-wrap;background:#eee;padding:1rem}</style>
<h1>Hermes Agent</h1><label>API key<input id=k type=password autocomplete=off></label><textarea id=q rows=5 placeholder='Message'></textarea><button id=b>Send</button>
<h2>Video job controls</h2><button onclick="job('briefing')">Run briefing</button> <button onclick="job('alerts')">Run alerts</button> <button onclick="job('recap')">Run recap</button> <button onclick="sim(true)">Simulate 429 on</button> <button onclick="sim(false)">Simulate 429 off</button><pre id=o>Ready</pre>
<script>const auth=()=>({'authorization':'Bearer '+k.value});b.onclick=async()=>{b.disabled=true;o.textContent='Working...';try{let r=await fetch('/v1/chat/completions',{method:'POST',headers:{...auth(),'content-type':'application/json'},body:JSON.stringify({model:'hermes-agent',messages:[{role:'user',content:q.value}]})});let d=await r.json();o.textContent=d.choices?.[0]?.message?.content||d.detail||JSON.stringify(d)}catch(e){o.textContent='Network error'}finally{b.disabled=false}};async function sim(e){o.textContent='Setting simulation...';try{let r=await fetch('/a3/simulate-429',{method:'POST',headers:{...auth(),'content-type':'application/json'},body:JSON.stringify({enabled:e})});o.textContent=JSON.stringify(await r.json())}catch(x){o.textContent='Network error'}}async function job(n){o.textContent='Running '+n+'...';try{let r=await fetch('/a3/jobs/'+n,{method:'POST',headers:auth()});o.textContent=JSON.stringify(await r.json())}catch(e){o.textContent='Network error'}}</script>"""


def parse_content_length(value: str | None) -> int:
    try:
        length = int(value or "0")
    except ValueError as exc:
        raise ValueError("invalid Content-Length") from exc
    if length < 0:
        raise ValueError("negative Content-Length")
    return length


def authorized(value: str | None) -> bool:
    expected = os.getenv("API_SERVER_KEY", "")
    return bool(expected) and hmac.compare_digest(value or "", f"Bearer {expected}")


def validate_chat_body(body: bytes | None) -> str | None:
    try:
        payload = json.loads(body or b"")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return "request body must be valid JSON"
    if not isinstance(payload, dict):
        return "request body must be a JSON object"
    return None


SIMULATE_FILE = os.path.join(os.getenv("HERMES_HOME", "/var/lib/hermes"), "SIMULATE_429")


def set_simulated_rate_limit(enabled: object, authorization: str | None) -> tuple[int, dict[str, object]]:
    """Reversible cloud rate-limit simulation (assignment 3.2): creates/removes $HERMES_HOME/SIMULATE_429."""
    if not authorized(authorization):
        return 401, {"ok": False, "error": "unauthorized"}
    if not isinstance(enabled, bool):
        return 400, {"ok": False, "error": "enabled must be true or false"}
    if enabled:
        with open(SIMULATE_FILE, "w", encoding="utf-8") as handle:
            handle.write("simulated cloud rate limit\n")
    else:
        try:
            os.remove(SIMULATE_FILE)
        except FileNotFoundError:
            pass
    print(json.dumps({"kind": "simulate_429", "enabled": enabled, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}), flush=True)
    return 200, {"ok": True, "simulate429": enabled}


def run_job(job: str, authorization: str | None) -> tuple[int, dict[str, object]]:
    if not authorized(authorization):
        return 401, {"ok": False, "error": "unauthorized"}
    if job not in RUNNABLE_JOBS:
        return 404, {"ok": False, "error": "unknown job"}
    if not JOB_LOCK.acquire(blocking=False):
        return 409, {"ok": False, "error": "another job is running"}
    try:
        try:
            result = subprocess.run([sys.executable, "-m", "jobs.runner", job], check=False, timeout=180)
        except subprocess.TimeoutExpired:
            return 504, {"ok": False, "job": job, "error": "job timed out"}
        if result.returncode:
            return 500, {"ok": False, "job": job, "error": "job failed"}
        return 200, {"ok": True, "job": job, "delivered": True}
    finally:
        JOB_LOCK.release()


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(HTML)
            return
        self._proxy()

    def do_POST(self) -> None:
        if self.path == "/a3/simulate-429":
            try:
                length = parse_content_length(self.headers.get("Content-Length"))
                if length > 1024:
                    self._reject_oversized(length)
                    return
                body = json.loads(self.rfile.read(length) or b"{}") if length else {}
                enabled = body.get("enabled") if isinstance(body, dict) else None
            except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
                enabled = None
            status, result = set_simulated_rate_limit(enabled, self.headers.get("Authorization"))
            payload = json.dumps(result, separators=(",", ":")).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if self.path.startswith("/a3/jobs/"):
            job = self.path.removeprefix("/a3/jobs/")
            status, result = run_job(job, self.headers.get("Authorization"))
            payload = json.dumps(result, separators=(",", ":")).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        self._proxy()

    def _drain_chunked(self) -> None:
        """Consume a chunked body (bounded) so rejecting it never resets the socket."""
        consumed = 0
        try:
            while consumed <= DRAIN_LIMIT:
                size_line = self.rfile.readline(1024)
                if not size_line:
                    return
                size = int(size_line.split(b";", 1)[0].strip() or b"0", 16)
                if size == 0:
                    self.rfile.readline(1024)
                    return
                consumed += size
                self.rfile.read(min(size + 2, DRAIN_LIMIT))
        except ValueError:
            return
        finally:
            self.close_connection = True

    def _reject_oversized(self, length: int) -> None:
        """Answer 413 only after consuming the request body.

        Replying while the client is still uploading makes the server close a
        half-read socket; Cloud Run's front end then sees a reset connection,
        treats the instance as failed and restarts it (observed 2026-11-18).
        Draining up to Cloud Run's own 32 MiB request cap avoids that.
        """
        remaining = min(length, DRAIN_LIMIT)
        while remaining > 0:
            chunk = self.rfile.read(min(65536, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
        payload = b'{"detail":"request body too large"}'
        self.close_connection = True
        self.send_response(413)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(payload)

    def _proxy(self) -> None:
        if self.headers.get("Transfer-Encoding"):
            self._drain_chunked()
            self.send_error(400, "Transfer-Encoding is not supported")
            return
        try:
            length = parse_content_length(self.headers.get("Content-Length"))
        except ValueError:
            self.send_error(400, "Invalid Content-Length")
            return
        if length > MAX_BODY:
            self._reject_oversized(length)
            return
        body = self.rfile.read(length) if length else None
        if self.command == "POST" and self.path == "/v1/chat/completions":
            error = validate_chat_body(body)
            if error:
                payload = json.dumps({"detail": error}, separators=(",", ":")).encode()
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
        headers = {key: value for key, value in self.headers.items() if key.lower() in {"authorization", "content-type"}}
        response_headers = {}
        try:
            for attempt in range(STARTUP_RETRIES + 1):
                try:
                    probe = urllib.request.Request(BACKEND + self.path, data=body, headers=headers, method=self.command)
                    response = urllib.request.urlopen(probe, timeout=190)
                    break
                except urllib.error.HTTPError as error:
                    # Hermes answers runtime_draining for a few seconds while the gateway
                    # (re)starts after a deploy or the planned 3-hour restart. Waiting
                    # here turns that window into a short delay instead of a user error.
                    if attempt < STARTUP_RETRIES and error.code in {400, 503}:
                        peek = error.read(4096)
                        if b"runtime_draining" in peek:
                            time.sleep(2)
                            continue
                        raise urllib.error.HTTPError(error.url, error.code, error.msg, error.headers, io.BytesIO(peek)) from None
                    raise
            with response:
                payload, status, content_type = response.read(MAX_BODY + 1), response.status, response.headers.get("Content-Type", "application/json")
                response_headers = {key: value for key, value in response.headers.items() if key.lower().startswith("x-a3-")}
                if len(payload) > MAX_BODY:
                    payload, status, content_type = b'{"detail":"upstream response too large"}', 502, "application/json"
                    response_headers = {}
        except urllib.error.HTTPError as error:
            payload, status, content_type = error.read(MAX_BODY + 1), error.code, "application/json"
            if len(payload) > MAX_BODY:
                payload, status = b'{"detail":"upstream response too large"}', 502
        except (urllib.error.URLError, TimeoutError):
            payload, status, content_type = b'{"detail":"agent unavailable"}', 502, "application/json"
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        for key, value in response_headers.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: object) -> None:
        print(f"web_ui {self.address_string()} {format % args}", flush=True)


if __name__ == "__main__":
    http.server.ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
