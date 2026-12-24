from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.agent.actions import discover
from app.agent.memory import meal_queries, recall
from app.agent.policy import APPROVE, DENY, merge, normalized, parse_literals, permitted
from app.agent.types import Intent, Memory, Preferences
from app.agent.workflow import literal


def test_hinglish_constraints_and_approval():
    text = "bhai kuch spicy veg manga de 300 ke andar"
    p = merge(Preferences(), literal(text), text)
    text = "peanuts bilkul nahi hona chahiye"
    p = merge(p, literal(text), text)
    assert p.diet == "veg" and p.budget == 300 and p.allergens == ["peanuts"]
    assert literal("isko do kar de").quantity == 2
    assert permitted("set", "isko do kar de")
    assert normalized("Haan, order confirm karo.") in APPROVE
    for phrase in [
        "haan",
        "haan, maybe order confirm karo",
        "nahi ruk ja, quantity change karni hai",
    ]:
        assert normalized(phrase) not in APPROVE
    assert normalized("Nahi ruk ja, quantity change karni hai.") in DENY


def test_delivery_wording_does_not_select_a_restaurant():
    text = "I want vegetarian meal under 300 that arrived 30 minutes I have allergy in peanuts"
    parsed = parse_literals(
        text,
        Intent(
            action="search",
            restaurant="arrived 30 minutes",
            diet="veg",
            budget=300,
            eta=30,
            allergens=["peanuts"],
        ),
    )
    assert parsed.restaurant is None
    preferences = merge(Preferences(), parsed, text)
    assert preferences.diet == "veg"
    assert preferences.budget == Decimal("299.99")
    assert preferences.eta == 30
    assert preferences.allergens == ["peanuts"]


@pytest.mark.asyncio
async def test_cheaper_search_uses_budget_per_requested_portion():
    memory = Memory(
        preferences=Preferences(
            diet="veg",
            allergens=["peanuts"],
            budget=Decimal("299.99"),
            eta=30,
            quantity=2,
        ),
        results=[{"price": "228.00"}],
        cart={"items": [{"dish_name": "Veg Manchurian", "unit_price": "228.00"}]},
    )
    calls = []
    messages = []
    turn = SimpleNamespace(
        tools=SimpleNamespace(
            call=AsyncMock(
                side_effect=lambda name, **kwargs: (
                    calls.append((name, kwargs)) or {"items": [], "total": 0}
                )
            )
        ),
        say=lambda kind, message: messages.append((kind, message)),
    )
    result = await discover(turn, memory, Intent(action="search", cheaper=True))
    assert result is None
    search, arguments = calls[0]
    assert search == "search_restaurants"
    assert arguments["max_price"] == "149.99"
    assert arguments["max_eta_minutes"] == 30
    assert arguments["excluded_allergens"] == ["peanuts"]
    assert messages[0][0] == "RECOMMENDATIONS"
    assert "for 2 portions under ₹149.99 each" in messages[0][1]
    assert "cart is unchanged" in messages[0][1]


@pytest.mark.parametrize("mode", ["usual", "recommend"])
async def test_unavailable_history_is_not_reordered(mode):
    history = {
        "items": [
            {
                "status": "DELIVERED",
                "restaurant": {"restaurant_id": "R001"},
                "items": [{"dish_id": "D0001", "dish_name": "Dosa", "quantity": 1}],
            }
        ]
    }
    tools = SimpleNamespace(call=AsyncMock(side_effect=[history, {"items": []}]))
    messages = []
    turn = SimpleNamespace(
        tools=tools,
        arrived=datetime.now(UTC),
        say=lambda kind, text: messages.append(text),
    )
    await recall(turn, Memory(), mode)
    assert [c.args[0] for c in tools.call.await_args_list] == [
        "get_order_history",
        "get_menu",
    ]
    assert "unavailable" in messages[0]


def test_indian_meal_windows():
    assert [meal_queries(h)[0] for h in (8, 13, 17, 21)] == [
        "idli",
        "thali",
        "chaat",
        "biryani",
    ]
