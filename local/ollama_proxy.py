#!/usr/bin/env python3
"""Loopback-only Ollama proxy that normalizes Host for Tailscale forwarding."""

from __future__ import annotations

import http.client
import http.server
import json
import os
from urllib.parse import urlsplit


LISTEN_HOST = "127.0.0.1"
LISTEN_PORT = int(os.getenv("A3_OLLAMA_PROXY_PORT", "11435"))
UPSTREAM_HOST = "127.0.0.1"
UPSTREAM_PORT = int(os.getenv("OLLAMA_PORT", "11434"))
MAX_REQUEST = 2_000_000
MAX_RESPONSE = 50_000_000
ALLOWED_PATHS = frozenset({"/api/tags", "/v1/chat/completions"})


def path_allowed(path: str) -> bool:
    return urlsplit(path).path in ALLOWED_PATHS


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        self._proxy()

    def do_POST(self) -> None:
        self._proxy()

    def _proxy(self) -> None:
        if not path_allowed(self.path):
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_error(400, "Invalid Content-Length")
            return
        if length < 0 or length > MAX_REQUEST or self.headers.get("Transfer-Encoding"):
            self.send_error(413 if length > MAX_REQUEST else 400)
            return
        body = self.rfile.read(length) if length else None
        headers = {
            "Accept": self.headers.get("Accept", "application/json"),
            "Content-Type": self.headers.get("Content-Type", "application/json"),
            "Host": f"{UPSTREAM_HOST}:{UPSTREAM_PORT}",
        }
        connection = http.client.HTTPConnection(UPSTREAM_HOST, UPSTREAM_PORT, timeout=240)
        try:
            connection.request(self.command, self.path, body=body, headers=headers)
            response = connection.getresponse()
            payload = response.read(MAX_RESPONSE + 1)
            if len(payload) > MAX_RESPONSE:
                self._json_error(502, "Ollama response too large")
                return
            self.send_response(response.status)
            self.send_header("Content-Type", response.getheader("Content-Type", "application/json"))
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)
        except (OSError, http.client.HTTPException):
            self._json_error(502, "Ollama unavailable")
        finally:
            connection.close()

    def _json_error(self, status: int, detail: str) -> None:
        payload = json.dumps({"detail": detail}, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: object) -> None:
        print(f"ollama_proxy {self.command} {urlsplit(self.path).path} {format % args}", flush=True)


if __name__ == "__main__":
    http.server.ThreadingHTTPServer((LISTEN_HOST, LISTEN_PORT), Handler).serve_forever()
