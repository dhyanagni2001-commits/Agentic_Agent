import unittest
from unittest.mock import AsyncMock, patch

import httpx

from fastapi.testclient import TestClient

import router.app as router_app
from router.app import app, health


class FakeClient:
    def __init__(self, response=None, error=None, calls=None):
        self.response = response
        self.error = error
        self.calls = calls if calls is not None else []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if self.error:
            raise self.error
        return self.response


class RouterApiTests(unittest.TestCase):
    def test_health_and_held_private_response(self):
        health.update(False, "test_offline")
        with TestClient(app) as client:
            status = client.get("/health")
            self.assertEqual(status.status_code, 200)
            self.assertFalse(status.json()["localAvailable"])
            response = client.post("/v1/chat/completions", json={
                "model": "a3-hybrid",
                "messages": [{"role": "user", "content": "This is confidential test data"}],
            })
        self.assertEqual(response.status_code, 200)
        self.assertIn("held", response.json()["choices"][0]["message"]["content"].lower())
        self.assertNotIn("confidential test data", response.text)

    def test_invalid_messages_are_rejected(self):
        with TestClient(app) as client:
            response = client.post("/v1/chat/completions", json={"messages": []})
        self.assertEqual(response.status_code, 400)

    def test_malformed_json_and_non_object_bodies_are_rejected(self):
        with TestClient(app) as client:
            malformed = client.post("/v1/chat/completions", content="{", headers={"content-type": "application/json"})
            array = client.post("/v1/chat/completions", json=[])
        self.assertEqual(malformed.status_code, 400)
        self.assertEqual(array.status_code, 400)

    def test_invalid_message_shapes_are_rejected(self):
        invalid = [
            {"messages": ["not-an-object"]},
            {"messages": [{"role": 123, "content": "hello"}]},
            {"messages": [{"role": "user", "content": {"unexpected": True}}]},
        ]
        with TestClient(app) as client:
            for body in invalid:
                with self.subTest(body=body):
                    self.assertEqual(client.post("/v1/chat/completions", json=body).status_code, 400)

    def test_router_authentication_fails_closed(self):
        with patch.object(router_app, "ROUTER_KEY", "expected"), TestClient(app) as client:
            missing = client.post("/v1/chat/completions", json={"messages": [{"role": "user", "content": "hello"}]})
            wrong = client.post(
                "/v1/chat/completions",
                headers={"authorization": "Bearer wrong"},
                json={"messages": [{"role": "user", "content": "hello"}]},
            )
        self.assertEqual(missing.status_code, 401)
        self.assertEqual(wrong.status_code, 401)

    def test_private_local_http_failure_is_held_without_cloud_call(self):
        health.update(True, "test_online")
        calls = []
        local_response = httpx.Response(503, json={"error": "offline"})
        with (
            patch.object(router_app, "check_local_once", new=AsyncMock(return_value=True)),
            patch.object(router_app, "_client", side_effect=lambda **_: FakeClient(local_response, calls=calls)),
            TestClient(app) as client,
        ):
            response = client.post("/v1/chat/completions", json={
                "messages": [{"role": "user", "content": "my private password is fake"}],
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["x-a3-route"], "held")
        self.assertIn("held", response.json()["choices"][0]["message"]["content"].lower())
        self.assertEqual(len(calls), 1)

    def test_private_local_connection_error_is_held(self):
        health.update(True, "test_online")
        error = httpx.ConnectError("offline")
        with (
            patch.object(router_app, "check_local_once", new=AsyncMock(return_value=True)),
            patch.object(router_app, "_client", side_effect=lambda **_: FakeClient(error=error)),
            TestClient(app) as client,
        ):
            response = client.post("/v1/chat/completions", json={
                "messages": [{"role": "user", "content": "confidential test"}],
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["x-a3-route"], "held")

    def test_streaming_private_hold_is_valid_sse_and_contains_no_prompt(self):
        health.update(False, "test_offline")
        with (
            patch.object(router_app, "check_local_once", new=AsyncMock(return_value=False)),
            TestClient(app) as client,
        ):
            response = client.post("/v1/chat/completions", json={
                "stream": True,
                "messages": [{"role": "user", "content": "private FAKE-SECRET-VALUE"}],
            })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("text/event-stream"))
        self.assertIn("data: [DONE]", response.text)
        self.assertIn('"finish_reason":"stop"', response.text)
        self.assertNotIn("FAKE-SECRET-VALUE", response.text)

    def test_simple_local_failure_falls_back_to_cloud_immediately(self):
        health.update(True, "test_online")
        calls = []
        local_response = httpx.Response(503, json={"error": "offline"})
        cloud_response = httpx.Response(200, json={"choices": [{"message": {"content": "cloud"}}]})

        def client_factory(*, local):
            return FakeClient(local_response if local else cloud_response, calls=calls)

        with (
            patch.object(router_app, "check_local_once", new=AsyncMock(return_value=True)),
            patch.object(router_app, "_client", side_effect=client_factory),
            patch.dict("os.environ", {"NVIDIA_API_KEY": "test-cloud-key"}),
            TestClient(app) as client,
        ):
            response = client.post("/v1/chat/completions", json={
                "messages": [{"role": "user", "content": "hello"}],
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["x-a3-route"], "cloud")
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][1]["json"]["model"], router_app.CLOUD_MODEL)

    def test_local_failure_without_cloud_key_is_service_unavailable(self):
        health.update(True, "test_online")
        local_response = httpx.Response(503, json={"error": "offline"})
        with (
            patch.object(router_app, "check_local_once", new=AsyncMock(return_value=True)),
            patch.object(router_app, "_client", side_effect=lambda **_: FakeClient(local_response)),
            patch.dict("os.environ", {"NVIDIA_API_KEY": ""}),
            TestClient(app) as client,
        ):
            response = client.post("/v1/chat/completions", json={
                "messages": [{"role": "user", "content": "hello"}],
            })
        self.assertEqual(response.status_code, 503)


if __name__ == "__main__":
    unittest.main()
