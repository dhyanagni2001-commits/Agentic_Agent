"""Keyless National Weather Service forecast client for the morning briefing."""

from __future__ import annotations

import json
from urllib.parse import urlparse
from urllib.request import Request, urlopen


PROVIDER = "NOAA/National Weather Service"
MAX_RESPONSE = 500_000


def _json(url: str, timeout: float) -> dict:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != "api.weather.gov":
        raise ValueError("unexpected weather API URL")
    request = Request(url, headers={
        "Accept": "application/geo+json",
        "User-Agent": "CSCI599-A3-Agentic-Agent github.com/dhyanagni2001-commits/Agentic_Agent",
    })
    with urlopen(request, timeout=timeout) as response:
        payload = response.read(MAX_RESPONSE + 1)
    if len(payload) > MAX_RESPONSE:
        raise ValueError("weather response too large")
    document = json.loads(payload)
    if not isinstance(document, dict):
        raise ValueError("invalid weather response")
    return document


def current_weather(latitude: float, longitude: float, *, timezone_name: str = "America/Los_Angeles", timeout: float = 10) -> str:
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("invalid weather coordinates")
    del timezone_name
    point = _json(f"https://api.weather.gov/points/{latitude:.4f},{longitude:.4f}", timeout)
    forecast_url = point.get("properties", {}).get("forecastHourly", "")
    forecast = _json(str(forecast_url), timeout)
    periods = forecast.get("properties", {}).get("periods", [])
    if not periods or not isinstance(periods[0], dict):
        raise ValueError("weather forecast has no periods")
    current = periods[0]
    temperature = float(current["temperature"])
    unit = str(current.get("temperatureUnit") or "F").upper()
    description = str(current.get("shortForecast") or "unknown conditions").strip()
    return f"{temperature:.0f}°{unit}, {description}"
