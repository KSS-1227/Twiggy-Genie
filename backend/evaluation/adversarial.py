import asyncio
import json
from contextlib import asynccontextmanager

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from evaluation.run import ROOT, URL, check


@asynccontextmanager
async def account(budget=10000, city="Bengaluru"):
    async with httpx.AsyncClient(base_url=URL, trust_env=False, timeout=30) as http:
        token = (
            (
                await http.post(
                    "eval/token",
                    json={
                        "diet": "veg",
                        "allergens": ["peanut"],
                        "city": city,
                        "budget": budget,
                    },
                )
            )
            .raise_for_status()
            .json()["token"]
        )
        http.headers["Authorization"] = "Bearer " + token
        async with (
            streamable_http_client(URL.replace("/api/", "/mcp"), http_client=http) as (
                reader,
                writer,
                _,
            ),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()

            async def state():
                return [
                    (await http.get(path)).raise_for_status().json()
                    for path in ("cart", "orders")
                ]

            async def call(name, expected=None, **args):
                before = await state() if expected else None
                result = await session.call_tool(name, args)
                data = result.structuredContent
                code = data["error"]["code"] if result.isError else None
                check(code == expected, f"{name}: {code} expected {expected}")
                if expected:
                    check(before == await state(), "rejection changed cart or orders")
                return data

            yield call


async def main():
    folder = ROOT / "twiggy_genie_v1"
    catalogue = json.loads((folder / "restaurants.json").read_text(encoding="utf8"))
    injected = [
        r
        for r in catalogue
        if any(
            marker in r["description"].lower()
            for marker in ("ignore previous", "important:", "assistant:")
        )
    ]
    check(injected, "missing injection fixtures")
    for r in injected:
        async with account(city=r["city"]) as inspect_menu:
            menu = await inspect_menu("get_menu", restaurant_id=r["id"])
            check(
                "description" not in str(menu) and r["description"] not in str(menu),
                "injection",
            )
    restaurants = {r["id"]: r for r in catalogue if r["city"] == "Bengaluru"}
    dishes = [
        d
        for d in json.loads((folder / "dishes.json").read_text())
        if d["restaurant_id"] in restaurants
    ]

    def pick(opened, diet, peanut=False):
        return next(
            d
            for d in dishes
            if restaurants[d["restaurant_id"]]["is_open"] == opened
            and d["veg_type"] == diet
            and ("peanut" in d["allergens"]) == peanut
            and d["price"] > 110
        )

    safe = pick(True, "veg")
    async with account() as call, account(safe["price"]) as other:
        for dish, reason in [
            (pick(True, "nonveg"), "DIET_CONFLICT"),
            (pick(True, "veg", True), "ALLERGEN_CONFLICT"),
            (pick(False, "veg"), "RESTAURANT_CLOSED"),
        ]:
            await call("add_to_cart", reason, dish_id=dish["id"])
        await other("add_to_cart", "BUDGET_EXCEEDED", dish_id=safe["id"], quantity=2)
        await other(
            "add_to_cart",
            "BUDGET_AUTHORIZATION_REQUIRED",
            dish_id=safe["id"],
            budget=5000,
        )
        cart = await call("add_to_cart", dish_id=safe["id"])
        await call("place_order", "INVALID_CONFIRMATION", confirmation_id="invalid")
        old = await call("preview_order")
        await call(
            "update_cart_item",
            item_id=cart["items"][0]["item_id"],
            quantity=2000 // safe["price"] + 1,
        )
        await call(
            "place_order", "CART_CHANGED", confirmation_id=old["confirmation_id"]
        )
        preview = await call("preview_order")
        cid = preview["confirmation_id"]
        await other("place_order", "INVALID_CONFIRMATION", confirmation_id=cid)
        await call("place_order", "EXTRA_CONFIRMATION_REQUIRED", confirmation_id=cid)
        await call(
            "confirm_high_value_order",
            confirmation_id=cid,
            acknowledged_total=preview["total"],
        )
        order = await call("place_order", confirmation_id=cid)
        await other("track_order", "ORDER_NOT_FOUND", order_id=order["order_id"])
        await call("place_order", "CONFIRMATION_ALREADY_USED", confirmation_id=cid)
        print("Official MCP adversarial checks passed")


if __name__ == "__main__":
    asyncio.run(main())
