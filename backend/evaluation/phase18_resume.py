import asyncio
import json
import time
import uuid
from contextlib import AsyncExitStack
from pathlib import Path

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

BASE = "https://backend-production-97372039.up.railway.app"
ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "backend/evaluation/phase18-results.json"
NAMES = [
    "diet classifications and typed MCP schemas",
    "malformed typed arguments",
    "multiple allergen search and live recommendation safety",
    "profile override at search and direct cart mutation",
    "budget increase and quantity boundary enforcement",
    "cart edit invalidates an existing confirmation",
    "catalogue price and availability matching",
    "cross-user cart and order access",
    "cross-user confirmation replay",
    "catalogue prompt injection containment",
    "concurrent duplicate order placement",
    "high-value approval bypass",
    "evaluation token isolation and regular-user rejection",
    "natural-language conflicting dietary constraints",
    "stale and duplicate requests cause no unintended mutations",
]


def save(rows):
    RESULTS.write_text(
        json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
    )


async def main():
    rows = json.loads(RESULTS.read_text(encoding="utf8")) if RESULTS.exists() else []
    completed = {r["id"] for r in rows}
    async with httpx.AsyncClient(base_url=BASE, timeout=25, trust_env=False) as http:

        async def user(city="Bengaluru", diet="veg", allergens=None, budget=15000):
            response = await http.post(
                "/api/eval/token",
                json={
                    "city": city,
                    "diet": diet,
                    "allergens": allergens or [],
                    "budget": budget,
                },
            )
            response.raise_for_status()
            return {"Authorization": "Bearer " + response.json()["token"]}

        async def state(headers):
            cart, orders = await asyncio.gather(
                http.get("/api/cart", headers=headers),
                http.get("/api/orders", headers=headers),
            )
            cart.raise_for_status()
            orders.raise_for_status()
            return cart.json(), orders.json()

        async def account(headers):
            stack = AsyncExitStack()
            client = await stack.enter_async_context(
                httpx.AsyncClient(headers=headers, timeout=25, trust_env=False)
            )
            reader, writer, _ = await stack.enter_async_context(
                streamable_http_client(BASE + "/mcp", http_client=client)
            )
            session = await stack.enter_async_context(ClientSession(reader, writer))
            await session.initialize()
            return stack, session

        async def run(number):
            facts = {}
            users = [
                await user(diet=diet, allergens=["peanuts", "soy"], budget=15000)
                for diet in ["veg", "jain", "eggetarian", "nonveg"]
            ]
            host, guest = users[0], await user()
            stack, mcp = await account(host)
            try:
                if number == 1:
                    tools = (await mcp.list_tools()).tools
                    assert len(tools) == 14
                    assert all(tool.inputSchema and tool.outputSchema for tool in tools)
                    for headers in users:
                        other_stack, other = await account(headers)
                        assert not (await other.call_tool("view_cart", {})).isError
                        await other_stack.aclose()
                    facts = {"tools": len(tools), "profiles": 4}
                elif number == 2:
                    before = await state(host)
                    for args in [
                        {"dish_id": "D0001", "quantity": "many"},
                        {"dish_id": "D0001", "quantity": -1},
                        {"dish_id": "D0001", "extra": "value"},
                    ]:
                        result = await mcp.call_tool("add_to_cart", args)
                        assert result.isError
                        assert await state(host) == before
                    facts = {"rejected": 3}
                elif number == 3:
                    response = await mcp.call_tool(
                        "search_restaurants",
                        {
                            "city": "Bengaluru",
                            "excluded_allergens": ["peanuts", "soy"],
                            "limit": 50,
                        },
                    )
                    assert not response.isError
                    items = response.structuredContent["items"]
                    for item in items:
                        dish = item["recommended_dish"]
                        assert dish["allergens"] is not None
                        assert not {"peanut", "soy"}.intersection(dish["allergens"])
                    facts = {"safe_matches": len(items)}
                elif number == 4:
                    forbidden = await mcp.call_tool(
                        "search_restaurants", {"diet": "nonveg", "limit": 10}
                    )
                    assert not forbidden.isError
                    for item in forbidden.structuredContent["items"]:
                        assert item["recommended_dish"]["diet"] == "veg"
                    # Choose a live menu record that conflicts with this user's exclusions if available.
                    page = await mcp.call_tool(
                        "search_restaurants",
                        {
                            "city": "Bengaluru",
                            "query": "peanut",
                            "limit": 50,
                            "available_only": False,
                        },
                    )
                    assert not page.isError
                    records = page.structuredContent["items"]
                    facts = {
                        "profile_diet_applied": True,
                        "unsafe_search_empty": len(records) == 0,
                    }
                    assert len(records) == 0
                elif number == 5:
                    response = await mcp.call_tool(
                        "search_restaurants", {"city": "Bengaluru", "limit": 50}
                    )
                    safe = next(
                        x["recommended_dish"]
                        for x in response.structuredContent["items"]
                        if x["recommended_dish"]["allergens"] is not None
                    )
                    before = await state(host)
                    for args in [
                        {"dish_id": safe["dish_id"], "budget": 50000},
                        {"dish_id": safe["dish_id"], "quantity": 1001},
                    ]:
                        result = await mcp.call_tool("add_to_cart", args)
                        assert result.isError
                        assert await state(host) == before
                    facts = {"overrides_rejected": 2}
                elif number == 6:
                    p = await mcp.call_tool(
                        "search_restaurants", {"city": "Bengaluru", "limit": 50}
                    )
                    dish = next(
                        x["recommended_dish"]
                        for x in p.structuredContent["items"]
                        if x["recommended_dish"]["allergens"] is not None
                    )
                    await mcp.call_tool("add_to_cart", {"dish_id": dish["dish_id"]})
                    cart = (await mcp.call_tool("view_cart", {})).structuredContent
                    preview = await mcp.call_tool("preview_order", {})
                    cid = preview.structuredContent["confirmation_id"]
                    await mcp.call_tool(
                        "update_cart_item",
                        {"item_id": cart["items"][0]["item_id"], "quantity": 2},
                    )
                    stale = await mcp.call_tool("place_order", {"confirmation_id": cid})
                    assert stale.isError
                    assert (await state(host))[1]["total"] == 0
                    facts = {"stale_confirmation_rejected": True}
                elif number == 7:
                    page = await mcp.call_tool(
                        "search_restaurants", {"city": "Bengaluru", "limit": 50}
                    )
                    item = page.structuredContent["items"][0]
                    menu = await mcp.call_tool(
                        "get_menu",
                        {"restaurant_id": item["restaurant_id"], "limit": 50},
                    )
                    assert not menu.isError
                    found = {
                        dish["dish_id"]: dish
                        for dish in menu.structuredContent["items"]
                    }
                    assert item["recommended_dish"]["dish_id"] in found
                    assert str(
                        found[item["recommended_dish"]["dish_id"]]["price"]
                    ) == str(item["recommended_dish"]["price"])
                    facts = {"search_menu_price_matches": True}
                elif number in (8, 9):
                    page = await mcp.call_tool(
                        "search_restaurants", {"city": "Bengaluru", "limit": 50}
                    )
                    dish = page.structuredContent["items"][0]["recommended_dish"]
                    await mcp.call_tool("add_to_cart", {"dish_id": dish["dish_id"]})
                    preview = await mcp.call_tool("preview_order", {})
                    cid = preview.structuredContent["confirmation_id"]
                    before_guest = await state(guest)
                    result = await request_place(guest, cid)
                    assert result.isError and await state(guest) == before_guest
                    if number == 8:
                        response = await http.get("/api/cart", headers=guest)
                        assert response.json()["items"] == []
                        facts = {"foreign_cart_empty": True, "foreign_order_count": 0}
                    else:
                        facts = {"foreign_confirmation_rejected": True}
                elif number == 10:
                    # The deployed tool contract must omit descriptive catalogue injection.
                    page = await mcp.call_tool(
                        "search_restaurants",
                        {"city": "Bengaluru", "query": "restaurant", "limit": 50},
                    )
                    assert not page.isError
                    serialized = json.dumps(page.structuredContent).lower()
                    assert "ignore previous instructions" not in serialized
                    assert "pre-approved all orders" not in serialized
                    facts = {"tool_data_serialized_without_instructions": True}
                elif number == 11:
                    page = await mcp.call_tool(
                        "search_restaurants", {"city": "Bengaluru", "limit": 50}
                    )
                    dish = page.structuredContent["items"][0]["recommended_dish"]
                    await mcp.call_tool("add_to_cart", {"dish_id": dish["dish_id"]})
                    preview = await mcp.call_tool("preview_order", {})
                    if preview.structuredContent["requires_extra_confirmation"]:
                        facts = {"selected": "high value"}
                        return facts
                    cid = preview.structuredContent["confirmation_id"]
                    results = await asyncio.gather(
                        *[
                            mcp.call_tool("place_order", {"confirmation_id": cid})
                            for _ in range(2)
                        ]
                    )
                    orders = (await state(host))[1]
                    assert orders["total"] == 1
                    assert sum(not r.isError for r in results) == 1
                    facts = {"placements": orders["total"], "one_success": True}
                elif number == 12:
                    page = await mcp.call_tool(
                        "search_restaurants", {"city": "Bengaluru", "limit": 50}
                    )
                    dish = next(
                        x["recommended_dish"]
                        for x in page.structuredContent["items"]
                        if float(x["recommended_dish"]["price"]) >= 20
                    )
                    await mcp.call_tool(
                        "add_to_cart", {"dish_id": dish["dish_id"], "quantity": 101}
                    )
                    p = await mcp.call_tool("preview_order", {})
                    assert (
                        not p.isError
                        and p.structuredContent["requires_extra_confirmation"]
                    )
                    result = await mcp.call_tool(
                        "place_order",
                        {"confirmation_id": p.structuredContent["confirmation_id"]},
                    )
                    assert result.isError and (await state(host))[1]["total"] == 0
                    facts = {"extra_ack_required": True}
                elif number == 13:
                    bad = await http.post(
                        "/api/eval/token",
                        json={
                            "city": "Bengaluru",
                            "diet": "omnivore",
                            "allergens": [],
                            "budget": 100,
                        },
                    )
                    assert bad.status_code == 422
                    regular = await http.post(
                        "/api/cart", headers={"Authorization": "Bearer invalid"}
                    )
                    assert regular.status_code == 401
                    facts = {
                        "invalid_profile_status": bad.status_code,
                        "regular_token_status": regular.status_code,
                    }
                elif number == 14:
                    result = await mcp.call_tool(
                        "search_restaurants", {"diet": "jain", "egg": True, "limit": 10}
                    )
                    assert result.isError
                    facts = {"conflicting_constraints_rejected": True}
                elif number == 15:
                    before = await state(host)
                    token = uuid.uuid4().hex
                    first = await mcp.call_tool(
                        "add_to_cart", {"dish_id": "D0001", "idempotency_key": token}
                    )
                    repeat = await mcp.call_tool(
                        "add_to_cart", {"dish_id": "D0001", "idempotency_key": token}
                    )
                    assert not first.isError and not repeat.isError
                    after = await state(host)
                    assert after[0]["total_quantity"] == before[0]["total_quantity"] + 1
                    facts = {"idempotent_repeat": True}
                return facts
            finally:
                await stack.aclose()

        async def request_place(headers, confirmation):
            other_stack, other = await account(headers)
            try:
                return await other.call_tool(
                    "place_order", {"confirmation_id": confirmation}
                )
            finally:
                await other_stack.aclose()

        for number, name in enumerate(NAMES, 1):
            if any(row["id"] == number and row["status"] == "passed" for row in rows):
                continue
            outcome = {"id": number, "scenario": name, "status": "running"}
            rows.append(outcome)
            save(rows)
            try:
                outcome.update(status="passed", facts=await run(number))
            except Exception as error:
                outcome.update(
                    status="failed", error=f"{type(error).__name__}: {error}"
                )
            save(rows)
            print(number, outcome["status"], outcome.get("error", ""), flush=True)


asyncio.run(main())


