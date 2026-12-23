"""Focused group journey against the disposable Phase 14 server."""

import asyncio
from uuid import uuid4

import httpx
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.session import create_engine
from app.models import Dish, Restaurant


async def main():
    settings = Settings()
    url = make_url(str(settings.database_url.get_secret_value()))
    assert (url.host, url.port, url.database) == ("127.0.0.1", 61847, "twiggy_test")
    engine = create_engine(settings.database_url)
    code = uuid4().hex
    async with AsyncSession(engine, expire_on_commit=False) as db:
        restaurant = Restaurant(
            source="synthetic",
            city="Mumbai",
            name="Group Test Kitchen",
            cuisines=["Indian"],
            external_id=code,
            latitude=19,
            longitude=73,
            available=True,
        )
        products = [
            Dish(
                restaurant=restaurant,
                name=name,
                external_id=code + name,
                category="meal",
                price_paise=price,
                available=True,
                prep_minutes=12,
                diet="veg",
                jain=False,
                allergens=allergens,
            )
            for name, price, allergens in (
                ("Dal", 120000, []),
                ("Rice", 100000, []),
                ("Peanut rice", 10000, ["peanuts"]),
            )
        ]
        db.add_all(products)
        await db.commit()
        dal, rice, nuts = (str(d.id) for d in products)
    await engine.dispose()

    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:8014/api/", trust_env=False
    ) as http:

        async def account():
            response = await http.post(
                "eval/token",
                json={
                    "city": "Mumbai",
                    "diet": "veg",
                    "allergens": ["peanut"],
                    "budget": 4000,
                },
            )
            return {
                "Authorization": "Bearer " + response.raise_for_status().json()["token"]
            }

        host, guest = await account(), await account()

        async def call(method, path, headers, body=None, status=200):
            response = await http.request(method, path, headers=headers, json=body)
            assert response.status_code == status, response.text
            return response.json()

        group = await call("POST", "groups", host)
        path = "groups/" + group["id"]
        await call("GET", path, guest, status=404)
        token = (await call("POST", path + "/invite", host))["token"]
        await call("DELETE", path + "/invite", host)
        await call("POST", "groups/join", guest, {"token": token}, status=404)
        token = (await call("POST", path + "/invite", host))["token"]
        await call("POST", "groups/join", guest, {"token": token})

        async def qty(headers, did, count, version):
            return await http.put(
                path + "/items/" + did,
                headers=headers,
                json={"quantity": count, "version": version},
            )

        state = await call("GET", path, host)
        version = state["version"]
        bad = await qty(guest, nuts, 1, version)
        assert (
            bad.status_code == 409
            and bad.json()["error"]["code"] == "ALLERGEN_CONFLICT"
        ), bad.text
        results = await asyncio.gather(
            qty(host, dal, 1, version), qty(guest, rice, 1, version)
        )
        assert sorted(r.status_code for r in results) == [200, 409]
        idx = next(i for i, r in enumerate(results) if r.status_code == 409)
        owner, product = [(host, dal), (guest, rice)][idx]
        assert (await qty(owner, product, 1, version + 1)).status_code == 200
        state = await call("GET", path, guest)
        assert state["total_paise"] == 220000
        assert (await qty(guest, dal, 0, state["version"])).json() == state
        assert (await qty(owner, product, 1, version + 1)).json()["version"] == state[
            "version"
        ]

        payload = {"approved": True, "version": state["version"], "total_paise": 220000}
        await call("POST", path + "/transfer", guest, payload, status=403)
        await call(
            "POST", path + "/transfer", host, {**payload, "approved": False}, status=422
        )
        await call("POST", "cart/items", host, {"dish_id": dal})
        await call("POST", path + "/transfer", host, payload, status=409)
        assert len((await call("GET", "cart", host))["items"]) == 1
        await call("DELETE", "cart", host)
        await call("POST", path + "/transfer", host, payload)
        await call("POST", path + "/transfer", host, payload, status=409)
        assert (await call("GET", path, guest))["closed"]
        preview = await call("POST", "orders/preview", host)
        assert preview["confirmation_status"] == "EXTRA_CONFIRMATION_REQUIRED"
        confirmation = {"confirmation_id": preview["confirmation_id"]}
        await call("POST", "orders", host, confirmation, status=409)
        await call(
            "POST",
            "orders/confirm-extra",
            host,
            {**confirmation, "acknowledged_total": preview["total"]},
        )
        order = await call("POST", "orders", host, confirmation)
        assert order["total"] == "2200.00"
        history = await call(
            "POST",
            "chat",
            host,
            {
                "message": "What did I order last time?",
                "client_message_id": uuid4().hex,
            },
        )
        assert "Dal" in history["message"] and "Rice" in history["message"], history[
            "message"
        ]
        await call("POST", "cart/items", guest, {"dish_id": rice})
        conversation = None
        for message in (
            "Isko do kar de.",
            "Proceed to checkout",
            "Nahi ruk ja, quantity change karni hai.",
        ):
            reply = await call(
                "POST",
                "chat",
                guest,
                {
                    "message": message,
                    "conversation_id": conversation,
                    "client_message_id": uuid4().hex,
                },
            )
            conversation = reply["conversation_id"]
            if message.startswith("Isko"):
                assert (await call("GET", "cart", guest))["total_quantity"] == 2, reply[
                    "message"
                ]
            elif message.startswith("Proceed"):
                assert reply["response_type"] == "ORDER_PREVIEW", reply["message"]
        assert (await call("GET", "orders", guest))["total"] == 0
        print(
            "Two-user group journey, high-value checkout, Hinglish and MCP order recall passed"
        )


if __name__ == "__main__":
    asyncio.run(main())
