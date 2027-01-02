from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from app.agent import weather
from app.agent.memory import REQUESTS, recall
from app.agent.types import Answer, Memory, Preferences
from app.agent.workflow import Turn


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "reading,query",
    [
        ((33, 1), "pav bhaji"),
        ((33, 0), "salad"),
        ((24, 0), "dal makhani"),
        ((25, 0), "dosa"),
        (None, None),
    ],
)
async def test_weather_search(monkeypatch, reading, query):
    lookup = AsyncMock(return_value=reading)
    monkeypatch.setattr(weather, "conditions", lookup)
    dish = {
        "dish_name": query or "Idli Sambar",
        "restaurant_name": "Test",
        "price": "120",
        "eta_minutes": 20,
        "diet": "veg",
        "allergens": [],
    }
    call = AsyncMock(
        return_value={
            "items": [
                {"recommended_dish": dict(dish, allergens=None)},
                {"recommended_dish": dish},
            ]
        }
    )
    turn = SimpleNamespace(
        uid=uuid4(),
        db=SimpleNamespace(scalar=AsyncMock(return_value="Mumbai")),
        arrived=datetime.now(UTC),
        tools=SimpleNamespace(call=call),
        answer=Answer(conversation_id=uuid4(), message=""),
    )
    turn.say = lambda *args: Turn.say(turn, *args)
    m = Memory(
        preferences=Preferences(diet="veg", allergens=["peanut"], budget=200, eta=30)
    )
    await recall(turn, m, REQUESTS["food for today's weather"])
    lookup.assert_awaited_once_with("mumbai")
    call.assert_awaited_once_with(
        "search_restaurants",
        query=query,
        limit=3,
        diet="veg",
        excluded_allergens=["peanut"],
        max_price="200",
        max_eta_minutes=30,
        spice_level=None,
        cuisine=None,
    )
    assert len(m.results) == 1
    assert ("weather unavailable" if not reading else "Mumbai") in turn.answer.message


@pytest.mark.asyncio
@pytest.mark.parametrize("city", weather.CENTRES)
async def test_local_thresholds_and_rain(monkeypatch, city):
    turn = SimpleNamespace(
        uid=uuid4(), db=SimpleNamespace(scalar=AsyncMock(return_value=city.title()))
    )
    cool, hot = weather.THRESHOLDS[city]
    lookup = AsyncMock()
    monkeypatch.setattr(weather, "conditions", lookup)
    for temp, rain, expected in [
        (cool - 0.1, 0, "cool"),
        (cool, 0, "mild"),
        (hot - 0.1, 0, "mild"),
        (hot, 0, "hot"),
        (cool - 1, 0.1, "wet"),
        (hot + 1, 0.1, "wet"),
    ]:
        lookup.return_value = temp, rain
        message, queries = await weather.suggestions(turn)
        assert f"{expected} weather" in message
        if rain:
            assert queries[0] == "pav bhaji"


@pytest.mark.asyncio
async def test_timeout(monkeypatch):
    monkeypatch.setattr(weather, "_cache", {})
    monkeypatch.setattr(
        httpx.AsyncClient, "get", AsyncMock(side_effect=httpx.ReadTimeout("timeout"))
    )
    assert await weather.conditions("mumbai") is None
