import json
import unittest

from router.logging import emit


class RoutingLoggingTests(unittest.TestCase):
    def test_unapproved_fields_cannot_leak_prompt_content(self):
        with self.assertLogs("a3.routing", level="INFO") as captured:
            emit(
                "route_result",
                "request-1",
                target="local",
                reason="simple_task",
                succeeded=True,
                prompt="TOP SECRET CONTENT",
                messages=[{"content": "TOP SECRET CONTENT"}],
            )
        record = json.loads(captured.output[0].split(":", 2)[-1])
        self.assertNotIn("prompt", record)
        self.assertNotIn("messages", record)
        self.assertNotIn("TOP SECRET CONTENT", captured.output[0])


if __name__ == "__main__":
    unittest.main()
