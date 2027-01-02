import math
from time import monotonic

import httpx
from sqlalchemy import select

from app.models import Address, Profile
from app.services.delivery import delivery_city

# Public city centres only. Never send a customer's address or GPS position.
CENTRES = {
    "bengaluru": (12.97, 77.59),
    "chennai": (13.08, 80.27),
    "delhi": (28.61, 77.21),
    "hyderabad": (17.39, 78.49),
    "mumbai": (19.08, 72.88),
    "pune": (18.52, 73.86),
}
# Open-Meteo ERA5-Land hourly temperature_2m at CENTRES, 2015–2024 IST.
# Nearest-rank 20th and 80th percentiles in °C (87,672 readings per city).
THRESHOLDS = {
    "bengaluru": (19.9, 26.4),
    "chennai": (25.1, 30.8),
    "delhi": (17.0, 31.2),
    "hyderabad": (22.4, 29.6),
    "mumbai": (25.0, 29.4),
    "pune": (21.8, 28.5),
}
_cache = {}


async def conditions(city):
    if city not in CENTRES:
        return None
    now = monotonic()
    if city in _cache and _cache[city][0] > now:
        return _cache[city][1]
    lat, lon = CENTRES[city]
    try:
        async with httpx.AsyncClient(timeout=2) as client:
            response = await client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,precipitation",
                },
            )
            response.raise_for_status()
            current = response.json()["current"]
            temp = float(current["temperature_2m"])
            rain = float(current["precipitation"])
            if not math.isfinite(temp) or not math.isfinite(rain) or rain < 0:
                return None
    except (httpx.HTTPError, ValueError, KeyError, TypeError, OverflowError):
        return None
    _cache[city] = now + 600, (temp, rain)
    return temp, rain


async def suggestions(turn):
    city = await turn.db.scalar(
        select(Address.city).where(Address.user_id == turn.uid, Address.is_default)
    )
    if not city:
        city = await turn.db.scalar(
            select(Profile.city).where(Profile.user_id == turn.uid)
        )
    city = delivery_city(city)
    reading = await conditions(city)
    if reading is None:
        return "Local weather unavailable.", ()
    temp, rain = reading
    cool, hot = THRESHOLDS[city]
    if rain > 0:
        label, queries = "wet weather", ("pav bhaji", "vada", "paratha")
    elif temp >= hot:
        label, queries = "hot weather", ("salad", "lemon rice", "fruit custard")
    elif temp < cool:
        label, queries = "cool weather", ("dal makhani", "paratha", "khichdi")
    else:
        label, queries = "mild weather", ("dosa", "chaat", "idli")
    return f"{city.title()} · {temp:.1f}°C · {label} (Open-Meteo).", queries
