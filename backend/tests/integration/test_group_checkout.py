import pytest
import sqlalchemy as sa
from test_cart import login, shop  # noqa: F401

from app.models import Dish, GroupCart, OrderItem, Profile


@pytest.mark.parametrize("host_veg", [True, False])
async def test_mixed_group_checkout(shop, db, host_veg):
    client, dishes = shop
    await login(client, diet="veg" if host_veg else "nonveg", budget=1000)
    host = dict(Authorization=client.headers["Authorization"])
    path = "/api/groups/" + (await client.post("/api/groups")).json()["id"]
    invite = (await client.post(path + "/invite")).json()
    await login(client, diet="nonveg" if host_veg else "veg", budget=1000)
    guest = dict(Authorization=client.headers["Authorization"])
    await client.post("/api/groups/join", json=invite)

    async def group():
        return (await client.get(path, headers=host)).json()

    async def item(who, name, **extra):
        return await client.put(
            path + "/items/" + dishes[name],
            headers=who,
            json={"version": (await group())["version"], "quantity": 1, **extra},
        )

    veg, meat = (host, guest) if host_veg else (guest, host)
    assert (await item(veg, "chicken", participant_id="guest")).status_code == 422
    assert (await item(veg, "chicken")).json()["error"]["code"] == "DIET_CONFLICT"
    for unsafe in ("nuts", "unknown"):
        assert (await item(meat, unsafe)).status_code == 409
    assert (await item(veg, "rice")).status_code == 200
    assert (await item(meat, "chicken")).status_code == 200
    assert (await item(meat, "idli")).status_code == 409
    state = await group()
    assert state["restaurant"]["name"] == "Kitchen"
    approval = {
        "approved": True,
        "version": state["version"],
        "total_paise": state["total_paise"],
    }

    async def transfer(who):
        return await client.post(path + "/transfer", headers=who, json=approval)

    assert (await transfer(guest)).status_code == 403

    async def diet(value):
        await db.execute(
            sa.update(Profile).where(Profile.user_id == meat_uid).values(diet=value)
        )
        await db.commit()

    g = await db.get(GroupCart, state["id"])
    meat_uid = next(u for u in g.members if (u == str(g.host_id)) != host_veg)
    await diet("veg")
    assert (await transfer(host)).json()["error"]["code"] == "DIET_CONFLICT"
    assert not (await group())["closed"]
    assert not (await client.get("/api/cart", headers=host)).json()["items"]
    await diet("nonveg")
    response = await transfer(host)
    assert response.status_code == 200, response.text
    assert (await transfer(host)).status_code == 409

    async def preview():
        return await client.post("/api/orders/preview", headers=host)

    await diet("veg")
    assert (await preview()).json()["error"]["code"] == "DIET_CONFLICT"
    await diet("nonveg")
    result = await preview()
    assert result.status_code == 200, result.text
    assert {
        a["participant"] for line in result.json()["items"] for a in line["allocations"]
    } == {"Host", "Guest 1"}
    payload = {"confirmation_id": result.json()["confirmation_id"]}

    async def place():
        return await client.post("/api/orders", headers=host, json=payload)

    await diet("veg")
    assert (await place()).json()["error"]["code"] == "DIET_CONFLICT"
    await diet("nonveg")
    assert (await place()).status_code == 200
    assert (await place()).json()["error"]["code"] == "CONFIRMATION_ALREADY_USED"
    assert all(
        i.diet_snapshot["allocations"]
        for i in await db.scalars(
            sa.select(OrderItem).where(OrderItem.dish_id.in_(dishes.values()))
        )
    )
    assert (
        await client.post(
            "/api/cart/items", headers=veg, json={"dish_id": dishes["chicken"]}
        )
    ).json()["error"]["code"] == "DIET_CONFLICT"


async def test_group_budget_ignores_personal_limit(shop, db):
    client, dishes = shop
    await login(client, budget=500)
    await db.execute(
        sa.update(Dish).where(Dish.id == dishes["rice"]).values(price_paise=18400)
    )
    await db.commit()
    personal = await client.patch("/api/cart", json={"budget": 300})
    assert personal.json()["active_budget"] == "300.00"
    path = "/api/groups/" + (await client.post("/api/groups")).json()["id"]
    group = (
        await client.put(
            path + "/items/" + dishes["rice"], json={"version": 0, "quantity": 2}
        )
    ).json()
    assert group["total_paise"] == 36800
    transfer = await client.post(
        path + "/transfer",
        json={"approved": True, "version": group["version"], "total_paise": 36800},
    )
    assert transfer.status_code == 200, transfer.text
    assert group["budget_paise"] == 50000 and group["remaining_paise"] == 13200
    preview = (await client.post("/api/orders/preview")).json()
    assert preview["active_budget"] == "500.00"
    assert preview["remaining_budget"] == "132.00"
    assert (
        await client.post(
            "/api/orders", json={"confirmation_id": preview["confirmation_id"]}
        )
    ).status_code == 200


async def test_group_budget_edits_and_checkout(shop, db):
    client, dishes = shop
    await login(client, budget=500)
    host = dict(Authorization=client.headers["Authorization"])
    path = "/api/groups/" + (await client.post("/api/groups")).json()["id"]
    invite = (await client.post(path + "/invite")).json()
    await login(client, budget=500)
    await client.post("/api/groups/join", json=invite)
    group = (await client.get(path)).json()
    assert group["budget_paise"] == 50000
    edit = {"version": group["version"], "budget_paise": 220000}
    assert (await client.patch(path + "/budget", json=edit)).status_code == 403
    client.headers.update(host)
    assert (await client.patch(path + "/budget", json=edit)).status_code == 200
    assert (await client.patch(path + "/budget", json=edit)).status_code == 409
    group = (
        await client.put(
            path + "/items/" + dishes["premium"],
            json={"version": edit["version"] + 1, "quantity": 1},
        )
    ).json()
    group = (
        await client.patch(
            path + "/budget", json={"version": group["version"], "budget_paise": 200000}
        )
    ).json()
    assert group["remaining_paise"] == -1

    async def transfer(state):
        return await client.post(
            path + "/transfer",
            json={
                "approved": True,
                "version": state["version"],
                "total_paise": state["total_paise"],
            },
        )

    denied = await transfer(group)
    assert denied.status_code == 409 and "₹0.01" in denied.json()["error"]["message"]
    assert (await client.get(path)).json() == group
    assert not (await client.get("/api/cart")).json()["items"]
    group = (
        await client.patch(
            path + "/budget", json={"version": group["version"], "budget_paise": 210000}
        )
    ).json()
    assert (await transfer(group)).status_code == 200
    assert (await client.patch(path + "/budget", json=edit)).status_code == 409
    preview = (await client.post("/api/orders/preview")).json()
    assert preview["active_budget"] == "2100.00"
    payload = {"confirmation_id": preview["confirmation_id"]}
    assert (await client.post("/api/orders", json=payload)).json()["error"][
        "code"
    ] == "EXTRA_CONFIRMATION_REQUIRED"
    assert (
        await client.post(
            "/api/orders/confirm-extra",
            json={**payload, "acknowledged_total": preview["total"]},
        )
    ).status_code == 200
    assert (await client.post("/api/orders", json=payload)).status_code == 200
    saved = await db.scalar(
        sa.select(Profile.default_budget_paise)
        .join(GroupCart, GroupCart.host_id == Profile.user_id)
        .where(GroupCart.id == group["id"])
    )
    assert saved == 50000
