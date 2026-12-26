import pytest
import sqlalchemy as sa
from test_cart import login, shop  # noqa: F401

from app.models import GroupCart, OrderItem, Profile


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
        i.diet_snapshot["allocations"] for i in await db.scalars(sa.select(OrderItem).where(OrderItem.dish_id.in_(dishes.values())))
    )
    assert (
        await client.post(
            "/api/cart/items", headers=veg, json={"dish_id": dishes["chicken"]}
        )
    ).json()["error"]["code"] == "DIET_CONFLICT"
