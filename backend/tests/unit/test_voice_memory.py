from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.agent.memory import meal_queries, recall
from app.agent.policy import APPROVE, DENY, merge, normalized, permitted
from app.agent.types import Memory, Preferences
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
