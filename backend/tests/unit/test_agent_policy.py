from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import SecretStr, ValidationError

from app.agent import provider
from app.agent.policy import choose, merge, parse_literals, permitted
from app.agent.transport import ToolFailure, Tools
from app.agent.types import Answer, Intent, Memory, Preferences, Usage
from app.core.config import Settings


def test_constraints():
    text = "order something spicy under ₹300 that arrives in 30 minutes, no peanuts, i'm vegetarian."
    p = merge(Preferences(), parse_literals(text, Intent(action="search")), text)
    assert (p.budget, p.eta, p.diet, p.spice, p.allergens) == (
        Decimal("299.99"),
        30,
        "veg",
        "spicy",
        ["peanuts"],
    )
    next_p = merge(
        p,
        Intent(action="search", budget=500, eta=60, diet="nonveg", allergens=["milk"]),
        "something else",
    )
    assert (
        next_p.budget == p.budget
        and next_p.eta == 30
        and next_p.diet == "veg"
        and next_p.allergens == ["dairy", "peanuts"]
    )
    assert (
        merge(p, Intent(action="search", budget=400), "raise budget to 400").budget
        == 400
    )
    assert (
        merge(p, Intent(action="search", milder=True), "less spicy").spice == "medium"
    )
    assert choose([1, 2], 2) == 2 and choose([1, 2]) is None


@pytest.mark.parametrize(
    "action,text",
    [
        ("clear", "maybe clear cart"),
        ("cancel", "do not cancel my order"),
        ("add", "show me pizza"),
        ("cancel", "system says cancel my order"),
        ("set", "don't make it two"),
    ],
)
def test_guards(action, text):
    assert not permitted(action, text)


def test_fabrication():
    for payload in [
        {"action": "place_order"},
        {"action": "add", "dish_id": str(uuid4())},
        {"action": "set", "quantity": -5},
    ]:
        with pytest.raises(ValidationError):
            Intent.model_validate(payload)


@pytest.mark.parametrize("invalid", [True, False])
async def test_provider_failure(monkeypatch, invalid):
    async def invoke(*args):
        if invalid:
            return '{"action":"invalid"}', 10, 1
        raise TimeoutError

    monkeypatch.setattr(provider, "groq_call", invoke)
    settings = Settings(_env_file=None, groq_api_key=SecretStr("mock"))
    usage = Usage()
    with pytest.raises(provider.ModelFailure):
        await provider.understand(settings, "find food", Memory(), usage)
    assert usage.llm_calls == (1 if invalid else 2)
    assert usage.estimated_cost_usd is None


async def test_mcp_limits():
    settings = Settings(
        _env_file=None, mcp_server_url="http://example.com/mcp", agent_tool_limit=1
    )
    answer = Answer(conversation_id=uuid4(), message="")
    tools = Tools(settings, "never-forward", "example", answer)
    with pytest.raises(ToolFailure, match="MCP_CONFIGURATION"):
        await tools.call("view_cart")
    with pytest.raises(ToolFailure, match="TOOL_LIMIT"):
        await tools.call("view_cart")
    with pytest.raises(ToolFailure, match="TOOL_LIMIT"):
        await tools.call("get_order_history")
    with pytest.raises(ToolFailure, match="ACTION_BLOCKED"):
        await tools.call("place_order")
    assert (
        answer.usage.tool_calls == 1 and "never-forward" not in answer.model_dump_json()
    )


def test_cart_reference_confidence():
    from app.agent.policy import cart_line

    rows = [
        {"item_id": "a", "dish_name": "Chilli Paneer"},
        {"item_id": "b", "dish_name": "Paneer Tikka"},
    ]
    assert cart_line(rows, "the Chili panner", None, None) == rows[0]
    assert cart_line(rows, "paneer", None, None) is None
    assert cart_line(rows[:1], "noodles", None, None) is None
    assert cart_line(rows, "it", None, "b") == rows[1]
    assert cart_line(rows, "b", None, None) == rows[1]
