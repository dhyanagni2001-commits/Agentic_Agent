import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from plugins.a3 import _claim_web_search_budget, _web_search


class WebSearchBudgetTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.environment = patch.dict(os.environ, {
            "HERMES_HOME": self.temporary.name,
            "A3_BRAVE_MONTHLY_QUERY_LIMIT": "2",
            "BRAVE_SEARCH_API_KEY": "test-key",
        })
        self.environment.start()

    def tearDown(self):
        self.environment.stop()
        self.temporary.cleanup()

    def test_budget_is_persistent_and_fails_closed(self):
        self.assertEqual(_claim_web_search_budget(), (1, 2))
        self.assertEqual(_claim_web_search_budget(), (2, 2))
        with self.assertRaisesRegex(RuntimeError, "budget exhausted"):
            _claim_web_search_budget()

        state = json.loads((Path(self.temporary.name) / "brave-query-budget.json").read_text())
        self.assertEqual(state["used"], 2)

    @patch("plugins.a3.search", return_value=[])
    def test_each_tool_call_claims_exactly_one_query(self, search_mock):
        result = json.loads(_web_search({"query": "assignment", "count": 3}))

        search_mock.assert_called_once_with("assignment", "test-key", count=3)
        self.assertEqual(result["monthlyQueriesUsed"], 1)
        self.assertEqual(result["monthlyQueryLimit"], 2)

    @patch("plugins.a3.search")
    def test_exhausted_budget_never_calls_brave(self, search_mock):
        _claim_web_search_budget()
        _claim_web_search_budget()

        with self.assertRaisesRegex(RuntimeError, "budget exhausted"):
            _web_search({"query": "must not run"})
        search_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
