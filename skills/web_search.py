"""Brave web-search skill with untrusted-result wrapping."""

from __future__ import annotations

import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .security import sanitize_untrusted


def search(query: str, api_key: str, *, count: int = 5, timeout: float = 10) -> list[dict[str, str]]:
    if not api_key:
        raise ValueError("search API key is required")
    count = max(1, min(count, 10))
    url = "https://api.search.brave.com/res/v1/web/search?" + urlencode({"q": query[:500], "count": count})
    request = Request(url, headers={"Accept": "application/json", "X-Subscription-Token": api_key})
    with urlopen(request, timeout=timeout) as response:
        payload = response.read(2_000_001)
    if len(payload) > 2_000_000:
        raise ValueError("search response too large")
    data = json.loads(payload)
    results = []
    for item in data.get("web", {}).get("results", [])[:count]:
        results.append({
            "title": sanitize_untrusted("web_search_title", str(item.get("title", ""))),
            "url": str(item.get("url", ""))[:2_000],
            "description": sanitize_untrusted("web_search", str(item.get("description", ""))),
        })
    return results
