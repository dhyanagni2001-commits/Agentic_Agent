import http.server
import json
import threading
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen

import local.ollama_proxy as ollama_proxy


class FakeOllama(http.server.BaseHTTPRequestHandler):
    observed_host = ""

    def do_GET(self):
        type(self).observed_host = self.headers.get("Host", "")
        payload = b'{"models":[]}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_):
        pass


class OllamaProxyTests(unittest.TestCase):
    def test_path_allowlist_ignores_query_but_rejects_unknown_paths(self):
        self.assertTrue(ollama_proxy.path_allowed("/api/tags?test=1"))
        self.assertTrue(ollama_proxy.path_allowed("/v1/chat/completions"))
        self.assertFalse(ollama_proxy.path_allowed("/api/delete"))

    def test_proxy_rewrites_untrusted_host_header(self):
        upstream = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
        proxy = http.server.ThreadingHTTPServer(("127.0.0.1", 0), ollama_proxy.Handler)
        upstream_thread = threading.Thread(target=upstream.serve_forever, daemon=True)
        proxy_thread = threading.Thread(target=proxy.serve_forever, daemon=True)
        upstream_thread.start()
        proxy_thread.start()
        try:
            with patch.object(ollama_proxy, "UPSTREAM_PORT", upstream.server_port):
                request = Request(
                    f"http://127.0.0.1:{proxy.server_port}/api/tags",
                    headers={"Host": "attacker-controlled.example"},
                )
                with urlopen(request, timeout=5) as response:
                    self.assertEqual(json.loads(response.read()), {"models": []})
            self.assertEqual(FakeOllama.observed_host, f"127.0.0.1:{upstream.server_port}")
        finally:
            proxy.shutdown()
            upstream.shutdown()
            proxy.server_close()
            upstream.server_close()


if __name__ == "__main__":
    unittest.main()
