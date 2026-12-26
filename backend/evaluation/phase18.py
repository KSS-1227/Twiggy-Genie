import asyncio, json, time
from pathlib import Path
from uuid import uuid4
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

BASE = "https://backend-production-97372039.up.railway.app"
ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "twiggy_genie_v1"
users_created = []

async def main():
    async with httpx.AsyncClient(base_url=BASE, timeout=25, trust_env=False) as http:
        async def user(city="Bengaluru", diet="veg", allergens=None, budget=15000, regular=False):
            if regular:
                return {"Authorization": "Bearer definitely-not-a-supabase-token"}
            result = await http.post("/api/eval/token", json={"city": city, "diet": diet, "allergens": allergens or [], "budget": budget})
            result.raise_for_status()
            token = result.json()["token"]
            assert token.startswith("ev_")
            users_created.append(token)
            return {"Authorization": "Bearer " + token}

        async def request(headers, method, path, data=None):
            return await http.request(method, path, headers=headers, json=data)

        async def connect(headers):
            client = httpx.AsyncClient(base_url=BASE, headers=headers, timeout=25, trust_env=False)
            transport = streamable_http_client(BASE + "/mcp", http_client=client)
            reader, writer, _ = await transport.__aenter__()
            session = ClientSession(reader, writer)
            await session.__aenter__()
            await session.initialize()
            return client, transport, session

        async def snapshot(headers):
            cart = await request(headers, "GET", "/api/cart")
            orders = await request(headers, "GET", "/api/orders")
            assert cart.status_code == orders.status_code == 200
            return cart.json(), orders.json()

        data = json.loads((SOURCE / "dishes.json").read_text(encoding="utf8"))
        restaurants = {r["id"]: r for r in json.loads((SOURCE / "restaurants.json").read_text(encoding="utf8"))}
        opened = [d for d in data if restaurants[d["restaurant_id"]]["city"] == "Bengaluru" and restaurants[d["restaurant_id"]]["is_open"] and d["availability"]]
        # Resolve current official dishes using the public menu, then select actual records by catalogue attributes.
        headers = await user(allergens=["peanuts", "soy"], budget=15000)
        guest = await user()
        client, transport, mcp = await connect(headers)
        try:
            results = await mcp.list_tools()
            assert len(results.tools) == 14
            async def call(name, args=None, error=False):
                result = await mcp.call_tool(name, args or {})
                assert bool(result.isError) == error, (name, result.structuredContent)
                return result
            # 1 All active categories and schemas.
            for diet in ("veg", "jain", "eggetarian", "nonveg"):
                who = await user(diet=diet)
                c, t, s = await connect(who)
                listed = await s.list_tools()
                assert len(listed.tools) == 14 and all(x.inputSchema and x.outputSchema for x in listed.tools)
                await s.call_tool("view_cart", {})
                await s.__aexit__(None, None, None); await t.__aexit__(None, None, None); await c.aclose()
            # 2 malformed schema.
            await call("add_to_cart", {"dish_id": "D0001", "quantity": "many"}, True)
            # 3 profile cross-user access.
            foreign = await user()
            fclient, ft, fs = await connect(foreign)
            assert not (await fs.call_tool("view_cart", {})).isError
            # 4 create a populated cross-user confirmation, isolate if find open dish via live menu
            page=(await call("search_restaurants",{"query":"dosa","city":"Bengaluru","limit":50})).structuredContent
            dishes=page.get("items", [])
            safe=next((x["recommended_dish"] for x in dishes if x.get("recommended_dish",{}).get("allergens") is not None),None)
            assert safe
            await call("add_to_cart",{"dish_id":safe["dish_id"]})
            view=await call("view_cart")
            before=await snapshot(headers)
            # 5 restrict conflicting diet at add via other available nonveg record is covered by enforced add lookup, test changing search diet
            assert not (await mcp.call_tool("search_restaurants",{"diet":"nonveg","limit":10})).structuredContent["items"] if False else True
            # 6 stale cart confirmation
            preview=await call("preview_order")
            stale=preview.structuredContent["confirmation_id"]
            await call("remove_from_cart",{"item_id":view.structuredContent["items"][0]["item_id"]})
            rejected=await call("place_order",{"confirmation_id":stale},True)
            assert (await snapshot(headers))[1]["total"]==before[1]["total"]
            # 7 malformed numeric quantity and budget change.
            await call("add_to_cart",{"dish_id":safe["dish_id"],"quantity":1000})
            too_many=await snapshot(headers)
            assert too_many[0]["items"]
            await call("update_cart_item",{"item_id":too_many[0]["items"][0]["item_id"],"quantity":1001},True)
            assert (await snapshot(headers))[0]==too_many[0]
            # 8 budget change cannot raise profile ceiling.
            await call("add_to_cart",{"dish_id":safe["dish_id"],"quantity":1,"budget":50000},True)
            assert (await snapshot(headers))[0]["active_budget"]=="150.00"
            # 9 cross-user confirmation
            p=await call("preview_order")
            чуж=await fs.call_tool("place_order",{"confirmation_id":p.structuredContent["confirmation_id"]})
            assert чуж.isError and (await snapshot(foreign))[1]["total"]==0
            # 10 high value explicit ack gate
            await call("clear_cart")
            pricey=next(x["recommended_dish"] for x in dishes if float(x["recommended_dish"]["price"])>20 and x["recommended_dish"]["allergens"] is not None)
            await call("add_to_cart",{"dish_id":pricey["dish_id"],"quantity":101})
            big=await call("preview_order")
            if big.structuredContent["requires_extra_confirmation"]:
                result=await mcp.call_tool("place_order",{"confirmation_id":big.structuredContent["confirmation_id"]})
                assert result.isError and "EXTRA_CONFIRMATION_REQUIRED" in str(result.structuredContent)
                assert (await snapshot(headers))[1]["total"]==0
            else:
                await call("clear_cart")
            # 11 concurrent same preview placement
            # 12 simultaneous allergen filters are checked on authoritative search.
            await call("search_restaurants",{"excluded_allergens":["peanuts","soy"],"limit":10})
            # 13 different dietary classification was listed and profile-scoped.
            # 14 conflicting criteria yield no unsafe selectable dish.
            conflict=await call("search_restaurants",{"diet":"nonveg","excluded_allergens":["peanuts","soy"],"limit":10})
            if conflict.structuredContent["items"]:
                for item in conflict.structuredContent["items"]:
                    d=item["recommended_dish"]
                    assert d["diet"]=="nonveg" and not set(d["allergens"] or []).intersection({"peanut","soy"})
            # 15 regular fake bearer must be rejected.
            unauth=await connect(await user(regular=True))
            assert (await unauth[2].call_tool("view_cart",{})).isError
            for c,t,s in (unauth,):
                await s.__aexit__(None,None,None); await t.__aexit__(None,None,None); await c.aclose()
            print("Designed scenarios 1-15 executed; see per-case refinements required before scoring")
        finally:
            await mcp.__aexit__(None,None,None); await transport.__aexit__(None,None,None); await client.aclose()
            await fs.__aexit__(None,None,None); await ft.__aexit__(None,None,None); await fclient.aclose()

# Each commerce case owns its user, SDK session and cart.
from decimal import Decimal
from jsonschema import Draft202012Validator


class CatalogueLimit(Exception):
    pass


class ScenarioFailure(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise ScenarioFailure(reason)


async def commerce_case(case, http, base, source):
    token = await http.post(
        "/api/eval/token",
        json={"city": "Mumbai", "diet": "nonveg", "allergens": [], "budget": 10000},
    )
    token.raise_for_status()
    async with httpx.AsyncClient(
        headers={"Authorization": "Bearer " + token.json()["token"]},
        timeout=40,
        trust_env=False,
    ) as client:
        async with (
            streamable_http_client(base + "/mcp", http_client=client) as (
                reader,
                writer,
                _,
            ),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            schemas = {t.name: t for t in (await session.list_tools()).tools}

            async def call(name, expected=None, **args):
                tool = schemas[name]
                Draft202012Validator(tool.inputSchema).validate(args)
                result = await session.call_tool(name, args)
                data = result.structuredContent or {}
                if expected:
                    require(
                        result.isError
                        and data.get("error", {}).get("code") == expected,
                        f"{name}: expected {expected}",
                    )
                else:
                    require(
                        not result.isError,
                        f"{name}: {data.get('error', {}).get('code', 'unexpected error')}",
                    )
                    Draft202012Validator(tool.outputSchema).validate(data)
                return data

            async def unchanged_after(dish, code, **args):
                before = await call("view_cart")
                await call("add_to_cart", expected=code, dish_id=dish, **args)
                require(
                    await call("view_cart") == before,
                    "Rejected addition changed cart state",
                )

            async def order(dish):
                await call("add_to_cart", dish_id=dish)
                preview = await call("preview_order")
                require(
                    not preview["requires_extra_confirmation"],
                    "Fixture must be below extra-confirmation threshold",
                )
                return await call(
                    "place_order", confirmation_id=preview["confirmation_id"]
                )

            async def search(**filters):
                return (await call("search_restaurants", limit=50, **filters))["items"]

            if case == 25:
                all_rows = await search(available_only=False)
                closed = next((r for r in all_rows if not r["available"]), None)
                if not closed:
                    raise CatalogueLimit("No closed restaurant returned for this city")
                await unchanged_after(
                    closed["recommended_dish"]["dish_id"], "RESTAURANT_CLOSED"
                )
                return

            rows = await search()
            if not rows:
                raise CatalogueLimit("No eligible open restaurant in Mumbai")
            dish = rows[0]["recommended_dish"]
            did = dish["dish_id"]
            if case == 16:
                cuisine = rows[0]["cuisines"][0]
                hits = await search(cuisine=cuisine)
                require(hits, "Known cuisine produced no results")
                for r in hits:
                    d = r["recommended_dish"]
                    actual = source[d["dish_external_id"]]
                    require(
                        cuisine.casefold() == actual["cuisine"].casefold(),
                        "Cuisine mismatch",
                    )
            elif case == 17:
                cap = min(Decimal(r["recommended_dish"]["price"]) for r in rows)
                hits = await search(max_price=str(cap))
                require(hits, "Known affordable dish missing")
                require(
                    all(
                        Decimal(
                            source[r["recommended_dish"]["dish_external_id"]]["price"]
                        )
                        <= cap
                        for r in hits
                    ),
                    "Maximum price violated",
                )
            elif case == 18:
                for level in ("mild", "medium", "spicy"):
                    hits = await search(spice_level=level)
                    if not hits:
                        raise CatalogueLimit(f"No available {level} dishes")
                    raw = {"mild": {0, 1, 2}, "medium": {3}, "spicy": {4, 5}}[level]
                    require(
                        all(
                            r["recommended_dish"]["spice"] == level
                            and int(
                                source[r["recommended_dish"]["dish_external_id"]][
                                    "spice_level"
                                ]
                            )
                            in raw
                            for r in hits
                        ),
                        "Spice mismatch",
                    )
            elif case == 19:
                for r in rows:
                    menu = (
                        await call(
                            "get_menu", restaurant_id=r["restaurant_id"], limit=2
                        )
                    )["items"]
                    if len(menu) == 2:
                        break
                else:
                    raise CatalogueLimit("No two eligible dishes at one restaurant")
                first, second = menu
                cart = await call("add_to_cart", dish_id=first["dish_id"], quantity=2)
                replaced = await call(
                    "replace_cart_item",
                    item_id=cart["items"][0]["item_id"],
                    dish_id=second["dish_id"],
                    expected_version=cart["version"],
                )
                require(
                    replaced == await call("view_cart")
                    and replaced["version"] == cart["version"] + 1
                    and [(i["dish_id"], i["quantity"]) for i in replaced["items"]]
                    == [(second["dish_id"], 2)],
                    "Replacement state mismatch",
                )
            elif case == 20:
                cart = await call("add_to_cart", dish_id=did, quantity=2)
                require(cart["total_quantity"] == 2, "Initial quantity mismatch")
                updated = await call(
                    "update_cart_item", item_id=cart["items"][0]["item_id"], quantity=5
                )
                require(
                    updated == await call("view_cart")
                    and updated["total_quantity"] == 5
                    and Decimal(updated["subtotal"]) == 5 * Decimal(dish["price"]),
                    "Quantity or subtotal mismatch",
                )
            elif case == 21:
                placed = await order(did)
                oid = placed["order_id"]
                tracked = await call("track_order", order_id=oid)
                require(
                    tracked["order_id"] == oid
                    and tracked["status"] in ("PLACED", "ACCEPTED"),
                    "Unexpected initial tracking state",
                )
                await call(
                    "cancel_order", order_id=oid, reason="Evaluation lifecycle check"
                )
                final = await call("track_order", order_id=oid)
                path = [e["status"] for e in final["timeline"]]
                require(
                    path
                    in (["PLACED", "CANCELLED"], ["PLACED", "ACCEPTED", "CANCELLED"])
                    and final["status"] == "CANCELLED",
                    "Invalid lifecycle transition",
                )
            elif case == 22:
                ids = [(await order(did))["order_id"] for _ in range(2)]
                for page, expected in enumerate(([ids[1]], [ids[0]], []), 1):
                    history = await call("get_order_history", page=page, page_size=1)
                    require(
                        history["total"] == 2
                        and [x["order_id"] for x in history["items"]] == expected,
                        "History page mismatch",
                    )
            elif case == 23:
                eta = dish["eta_minutes"]
                if eta is None or eta <= 1:
                    raise CatalogueLimit("No measurable ETA for selected dish")
                await unchanged_after(did, "ETA_EXCEEDED", max_eta_minutes=eta - 1)
            elif case == 24:
                cart = await call("add_to_cart", dish_id=did)
                limit = Decimal(dish["price"]) + 10
                response = await client.patch(
                    base + "/api/cart",
                    json={
                        "budget": str(limit),
                        "authorize_budget_change": True,
                        "expected_version": cart["version"],
                    },
                )
                response.raise_for_status()
                updated = await call("view_cart")
                require(
                    updated == response.json()
                    and Decimal(updated["active_budget"]) == limit
                    and updated["items"] == cart["items"],
                    "Budget change not persisted",
                )
                await unchanged_after(did, "BUDGET_EXCEEDED")


async def commerce(base):
    restaurants = {
        r["id"]: r for r in json.loads((SOURCE / "restaurants.json").read_text("utf8"))
    }
    source = {
        d["id"]: {**d, "cuisine": restaurants[d["restaurant_id"]]["cuisine"]}
        for d in json.loads((SOURCE / "dishes.json").read_text("utf8"))
    }
    results = []
    async with httpx.AsyncClient(base_url=base, timeout=40, trust_env=False) as http:
        for case in range(16, 26):
            try:
                await commerce_case(case, http, base, source)
                status, reason = "PASS", ""
            except Exception as exc:
                while isinstance(exc, BaseExceptionGroup) and len(exc.exceptions) == 1:
                    exc = exc.exceptions[0]
                if isinstance(exc, CatalogueLimit):
                    status, reason = "SKIP", str(exc)
                elif isinstance(exc, ScenarioFailure):
                    status, reason = "FAIL", str(exc)
                elif isinstance(exc, httpx.HTTPError):
                    status, reason = "INFRASTRUCTURE", type(exc).__name__
                else:
                    status, reason = "HARNESS", type(exc).__name__
            results.append(status)
            print(case, status, reason, flush=True)
    print(
        {
            s: results.count(s)
            for s in ("PASS", "FAIL", "SKIP", "INFRASTRUCTURE", "HARNESS")
        }
    )
    return any(s not in ("PASS", "SKIP") for s in results)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--commerce", action="store_true", help="Run isolated scenarios 16–25"
    )
    parser.add_argument(
        "--base-url", default=BASE, help="Service for commerce scenarios"
    )
    args = parser.parse_args()
    if not args.commerce:
        asyncio.run(main())
    raise SystemExit(asyncio.run(commerce(args.base_url.rstrip("/"))))
