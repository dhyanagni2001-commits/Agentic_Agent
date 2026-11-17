"""Keyless Open-Meteo current-weather client for the morning briefing."""

from __future__ import annotations

import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen


WEATHER_CODES = {
    0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast",
    45: "fog", 48: "freezing fog", 51: "light drizzle", 53: "drizzle",
    55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 80: "rain showers",
    81: "rain showers", 82: "heavy showers", 95: "thunderstorm",
}


def current_weather(latitude: float, longitude: float, *, timezone_name: str = "America/Los_Angeles", timeout: float = 10) -> str:
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("invalid weather coordinates")
    query = urlencode({
        "latitude": latitude,
        "longitude": longitude,
        "current": "temperature_2m,apparent_temperature,weather_code",
        "temperature_unit": "fahrenheit",
        "timezone": timezone_name,
    })
    request = Request(f"https://api.open-meteo.com/v1/forecast?{query}", headers={"User-Agent": "CSCI599-A3/1.0"})
    with urlopen(request, timeout=timeout) as response:
        payload = response.read(200_001)
    if len(payload) > 200_000:
        raise ValueError("weather response too large")
    current = json.loads(payload).get("current", {})
    temperature = float(current["temperature_2m"])
    apparent = float(current["apparent_temperature"])
    description = WEATHER_CODES.get(int(current.get("weather_code", -1)), "unknown conditions")
    return f"{temperature:.0f}°F, feels {apparent:.0f}°F, {description}"
