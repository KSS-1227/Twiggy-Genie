from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.agent.actions import change, discover
from app.agent.memory import meal_queries, recall
from app.agent.policy import APPROVE, DENY, merge, normalized, parse_literals, permitted
from app.agent.types import Intent, Memory, Preferences
from app.agent.workflow import Turn, literal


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


@pytest.mark.asyncio
async def test_eta_extension_is_offered_only_as_an_unapproved_proposal():
    memory = Memory(
        preferences=Preferences(
            diet="veg", allergens=["peanuts"], budget=Decimal(300), eta=30
        )
    )
    calls = []
    messages = []
    tools = SimpleNamespace(
        call=AsyncMock(
            side_effect=[
                {"items": [], "total": 0, "suggestions": ["increase_eta"]},
                {"items": [{"dish_id": "D1"}], "total": 1, "suggestions": []},
            ]
        )
    )
    original_call = tools.call

    async def record_call(name, **kwargs):
        calls.append((name, kwargs))
        return await original_call(name, **kwargs)

    tools.call = record_call
    turn = SimpleNamespace(
        tools=tools,
        ask=lambda text: messages.append(text),
        say=lambda *_: None,
    )
    result = await discover(turn, memory, Intent(action="search"))
    assert result is None
    assert memory.preferences.eta == 30
    assert memory.resume == Intent(action="search", eta=60)
    assert calls[1][1]["max_eta_minutes"] == 60
    assert calls[1][1]["diet"] == "veg"
    assert calls[1][1]["excluded_allergens"] == ["peanuts"]
    assert calls[1][1]["max_price"] == "300"
    assert "eligible options within 60 minutes" in messages[0]
    assert "fastest eligible option is estimated at 60 minutes" not in messages[0]


@pytest.mark.asyncio
async def test_eta_extension_never_suggests_a_limit_without_an_eligible_match():
    memory = Memory(preferences=Preferences(diet="veg", allergens=["peanuts"], eta=30))
    calls = []
    messages = []
    tools = SimpleNamespace(
        call=AsyncMock(
            side_effect=[
                {"items": [], "total": 0, "suggestions": ["increase_eta"]},
                {"items": [], "total": 0, "suggestions": []},
                {"items": [{"eta_minutes": 255}], "total": 1, "suggestions": []},
                {"items": [{"eta_minutes": 255}], "total": 1, "suggestions": []},
            ]
        )
    )
    original_call = tools.call

    async def record_call(name, **kwargs):
        calls.append((name, kwargs))
        return await original_call(name, **kwargs)

    tools.call = record_call
    turn = SimpleNamespace(
        tools=tools,
        ask=lambda text: messages.append(text),
        say=lambda *_: None,
    )
    await discover(turn, memory, Intent(action="search"))
    assert calls[1][1]["max_eta_minutes"] == 60
    assert calls[2][1]["max_eta_minutes"] == 1440
    assert calls[3][1]["max_eta_minutes"] == 255
    assert memory.resume == Intent(action="search", eta=255)
    assert "255 minutes" in messages[0] and "60 minutes" not in messages[0]


@pytest.mark.asyncio
async def test_accepting_an_eta_proposal_updates_conversation_limit():
    turn = Turn.__new__(Turn)
    turn.row = SimpleNamespace(updated_at=datetime.now(UTC))
    turn.arrived = datetime.now(UTC)
    turn.text = "yes"
    turn.accepting_resume = False
    turn.resuming = False
    memory = Memory(
        preferences=Preferences(eta=30), resume=Intent(action="search", eta=60)
    )
    memory.search_offer = True
    state = await turn.understand({"memory": memory})
    assert state["route"] == "merge" and turn.accepting_resume
    turn.merge({"memory": memory, "intent": state["intent"]})
    assert memory.preferences.eta == 60 and memory.resume is None


@pytest.mark.asyncio
async def test_conversational_add_does_not_replay_a_cached_eta():
    dish = {
        "dish_id": "D1",
        "dish_name": "Vegetable Bowl",
        "restaurant_id": "R1",
        "restaurant_name": "Kitchen",
        "price": "150.00",
        "diet": "veg",
        "allergens": [],
        "spice": "mild",
    }
    memory = Memory(
        preferences=Preferences(
            diet="veg", allergens=["peanuts"], budget=Decimal(300), eta=60
        ),
        results=[dish],
        cart={"version": 3, "max_eta_minutes": 30, "items": [], "restaurant": None},
    )
    updated = {
        "version": 4,
        "items": [
            {
                "item_id": "I1",
                "dish_id": "D1",
                "dish_name": "Vegetable Bowl",
                "quantity": 1,
            }
        ],
        "total": "150.00",
        "delivery_fee": "0.00",
    }
    tools = SimpleNamespace(call=AsyncMock(return_value=updated))
    turn = SimpleNamespace(
        tools=tools,
        text="add the first option",
        say=lambda *_: None,
        ask=lambda *_: None,
        answer=SimpleNamespace(cart=None),
        resuming=False,
    )
    await change(turn, memory, Intent(action="add", ordinal=1))
    args = tools.call.await_args.kwargs
    assert "max_eta_minutes" not in args
    assert args["budget"] == "300"
    assert memory.preferences.allergens == ["peanuts"]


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


@pytest.mark.parametrize(
    ("text", "minutes"),
    [
        ("change delivery time to 60 minutes", 60),
        ("i can wait one hour", 60),
        ("increase my delivery limit to 45 minutes", 45),
        ("remove my delivery time restriction", 0),
        ("don't increase my delivery limit to 60 minutes", None),
        ("can i wait one hour?", None),
    ],
)
def test_explicit_delivery_changes(text, minutes):
    from app.agent.policy import delivery_change

    assert delivery_change(text) == minutes


@pytest.mark.parametrize(
    "phrase",
    [
        "within 60 min",
        "under 60 minutes",
        "within an hour",
        "60 minutes is fine",
        "1 ghante ke andar",
        "60 min mein chahiye",
    ],
)
def test_latest_explicit_duration_overrides_stale_eta(phrase):
    old = Preferences(eta=30, budget=Decimal(300), diet="veg", allergens=["peanuts"])
    updated = merge(old, Intent(action="search", eta=30), phrase)
    assert updated == old.model_copy(update={"eta": 60})


@pytest.mark.parametrize(
    "reply",
    [
        "yes",
        "yeah",
        "yeah continue",
        "sure",
        "go ahead",
        "okay",
        "haan",
        "kar do",
        "dikhao",
        "haan dikhao",
    ],
)
async def test_only_active_search_offers_consume_assent(reply):
    turn = Turn.__new__(Turn)
    turn.text = reply
    turn.arrived = datetime.now(UTC)
    turn.ask = lambda question: None
    memory = Memory(search_offer=True, resume=Intent(action="search", eta=60))
    assert (await turn.understand({"memory": memory}))["intent"] == memory.resume
    memory.offer_expires = turn.arrived
    assert (await turn.understand({"memory": memory}))["route"] != "merge"
    memory.pending = {"test": True}
    if reply not in APPROVE:
        assert (await turn.understand({"memory": memory}))["route"] == "render"


def test_time_unit_does_not_become_a_new_spending_limit():
    text = "show meals under 60 minutes"
    parsed = parse_literals(text, Intent(action="search", budget=60))
    assert parsed.budget is None
    assert merge(Preferences(eta=30, budget=Decimal(300)), parsed, text).budget == 300
