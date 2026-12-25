import asyncio
import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.ingestion.synthetic import INJECTIONS
from app.models import (
    Cart,
    CartItem,
    CartRequest,
    Dish,
    OrderConfirmation,
    Profile,
    Restaurant,
    User,
)
from app.schemas.cart import Add
from app.schemas.identity import Principal
from app.services.cart import cart_operation
from app.services.cart_rules import CartError
from app.services.delivery import IST

ROOT = "/api/cart"
ITEMS = ROOT + "/items"


async def login(client, diet="veg", budget=300):
    response = await client.post(
        "/api/eval/token",
        json={
            "city": "Mumbai",
            "diet": diet,
            "allergens": [" Peanut ", "soy"],
            "budget": budget,
        },
    )
    assert response.status_code == 200
    client.headers["Authorization"] = "Bearer " + response.json()["token"]


def restaurant(name, city="Mumbai", **kw):
    return Restaurant(
        source="synthetic",
        name=name,
        description=INJECTIONS[0],
        external_id=name,
        city=city,
        cuisines=["Indian"],
        latitude=19,
        longitude=73,
        available=True,
        **kw,
    )


def dish(parent, name, price=10000, **changes):
    values = {
        "name": name,
        "description": INJECTIONS[2],
        "external_id": name,
        "category": "meal",
        "price_paise": price,
        "available": True,
        "prep_minutes": 10,
        "diet": "veg",
        "jain": False,
        "allergens": [],
    }
    return Dish(restaurant=parent, **(values | changes))


@pytest.fixture
async def shop(db, api):
    client, settings = api
    settings.city_references = {"Mumbai": (19.01, 73)}
    a = restaurant("Kitchen")
    rows = [
        dish(a, "rice", jain=True),
        dish(a, "paneer", 15000, prep_minutes=20, allergens=["dairy"]),
        dish(a, "egg", diet="egg", allergens=["egg"]),
        dish(a, "chicken", diet="nonveg"),
        dish(a, "nuts", allergens=["peanuts"]),
        dish(a, "sauce", allergens=["soy", "dairy"]),
        dish(a, "unknown", allergens=None),
        dish(a, "sold", available=False),
        dish(a, "dal", 5000, jain=True),
        dish(a, "expensive", 200000),
        dish(a, "premium", 200001),
        dish(restaurant("Other"), "idli"),
        dish(restaurant("Night", hours={"open": "22:00", "close": "02:00"}), "late"),
        dish(restaurant("Far", "Pune"), "far"),
    ]
    db.add_all(rows)
    await db.commit()
    await login(client)
    return client, {r.name: str(r.id) for r in rows}


async def add(client, did, **fields):
    return await client.post(ITEMS, json={"dish_id": did, **fields})


async def read(client):
    response = await client.get(ROOT)
    assert response.status_code == 200, response.text
    return response.json()


def rejected(response, code, status=409):
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code
    return response.json()["error"].get("details", {})


async def test_lifecycle(shop):
    client, ids = shop
    empty = await read(client)
    assert (
        empty["version"] == 0
        and not empty["items"]
        and not empty["eligible_for_checkout"]
    )
    assert (await client.delete(ROOT)).json() == empty
    added = await add(client, ids["rice"], expected_version=0)
    assert added.status_code == 200, added.text
    assert added.json() == await read(client)
    assert (
        "Ignore previous" not in added.text and "Automatically place" not in added.text
    )
    item = ITEMS + "/" + added.json()["items"][0]["item_id"]
    result = (await add(client, ids["rice"])).json()
    assert (
        result["version"] == 2
        and result["total_quantity"] == 2
        and len(result["items"]) == 1
    )
    assert (await client.patch(item, json={"quantity": 2})).json() == result
    result = (await client.patch(item, json={"quantity": 1})).json()
    assert result["version"] == 3 and result["total_quantity"] == 1
    result = (await add(client, ids["paneer"])).json()
    assert result["estimated_delivery_minutes"] == 23 and result["location_estimated"]
    assert (
        result["total"] == result["subtotal"] == "250.00"
        and result["delivery_fee"] == "0.00"
    )
    assert result["remaining_budget"] == "50.00" and result["eligible_for_checkout"]
    rejected(
        await client.delete(item, params={"expected_version": 3}),
        "CART_VERSION_CONFLICT",
    )
    assert (await client.delete(item, params={"expected_version": 4})).json()[
        "version"
    ] == 5
    rejected(await client.delete(item), "CART_ITEM_NOT_FOUND", 404)
    result = (await client.delete(ROOT)).json()
    assert result["version"] == 6 and not result["items"] and not result["restaurant"]
    assert (await client.delete(ROOT)).json() == result
    assert (await add(client, ids["idli"])).status_code == 200


@pytest.mark.parametrize(
    ("diet", "accepted", "blocked"),
    [
        ("veg", "paneer", "egg"),
        ("jain", "rice", "paneer"),
        ("eggetarian", "egg", "chicken"),
        ("nonveg", "chicken", "nuts"),
    ],
)
async def test_direct_diet(shop, diet, accepted, blocked):
    client, ids = shop
    await login(client, diet)
    rejected(
        await add(client, ids[blocked]),
        "ALLERGEN_CONFLICT" if blocked == "nuts" else "DIET_CONFLICT",
    )
    assert (await add(client, ids[accepted])).status_code == 200


@pytest.mark.parametrize(
    ("name", "code"),
    [
        ("nuts", "ALLERGEN_CONFLICT"),
        ("sauce", "ALLERGEN_CONFLICT"),
        ("unknown", "ALLERGEN_DATA_UNKNOWN"),
        ("sold", "DISH_UNAVAILABLE"),
        ("far", "CITY_MISMATCH"),
        ("late", "RESTAURANT_CLOSED"),
    ],
)
async def test_direct_rejections(shop, name, code):
    client, ids = shop
    rejected(await add(client, ids[name]), code)
    assert (await read(client))["version"] == 0


async def test_inputs(shop, api):
    client, ids = shop
    api[1].cart_quantity_limit = 3
    for quantity in [0, -1, 1.2, 1.0, True, "2", 4]:
        rejected(
            await add(client, ids["rice"], quantity=quantity), "INVALID_QUANTITY", 422
        )
    for field in ["total", "unit_price", "user_id", "diet", "allergens"]:
        assert (await add(client, ids["rice"], **{field: 0})).status_code == 422
    rejected(await add(client, str(uuid4())), "DISH_UNAVAILABLE", 404)
    await add(client, ids["rice"], quantity=3)
    rejected(await add(client, ids["rice"]), "INVALID_QUANTITY", 422)
    assert (await read(client))["total_quantity"] == 3
    client.headers.clear()
    assert (await client.get(ROOT)).status_code == 401
    assert (await add(client, ids["rice"])).status_code == 401


async def test_replace_and_ownership(shop):
    client, ids = shop
    first = (await add(client, ids["paneer"], quantity=2)).json()
    item = ITEMS + "/" + first["items"][0]["item_id"]
    path = item + "/replace"
    rejected(await add(client, ids["idli"]), "RESTAURANT_MISMATCH")
    rejected(await client.post(path, json={"dish_id": ids["egg"]}), "DIET_CONFLICT")
    rejected(
        await client.post(path, json={"dish_id": ids["idli"]}), "RESTAURANT_MISMATCH"
    )
    assert await read(client) == first
    changed = (await client.post(path, json={"dish_id": ids["rice"]})).json()
    assert (
        changed["version"] == 2
        and changed["total"] == "200.00"
        and changed["total_quantity"] == 2
    )
    await add(client, ids["dal"])
    path = ITEMS + "/" + changed["items"][0]["item_id"] + "/replace"
    merged = (await client.post(path, json={"dish_id": ids["dal"]})).json()
    assert (
        merged["total_quantity"] == 3
        and len(merged["items"]) == 1
        and merged["version"] == 4
    )
    owner = client.headers["Authorization"]
    item = ITEMS + "/" + merged["items"][0]["item_id"]
    await login(client)
    assert not (await read(client))["items"]
    for resp in (
        await client.patch(item, json={"quantity": 5}),
        await client.delete(item),
        await client.post(item + "/replace", json={"dish_id": ids["rice"]}),
    ):
        rejected(resp, "CART_ITEM_NOT_FOUND", 404)
    client.headers["Authorization"] = owner
    assert await read(client) == merged


async def test_budget_and_suggestions(shop):
    client, ids = shop
    first = (await add(client, ids["rice"], budget=250, max_eta_minutes=15)).json()
    assert first["budget_source"] == "explicit"
    rejected(await add(client, ids["paneer"]), "ETA_EXCEEDED")
    info = rejected(await add(client, ids["rice"], quantity=2), "BUDGET_EXCEEDED")
    assert [
        info[k]
        for k in [
            "current_total",
            "proposed_total",
            "applicable_budget",
            "amount_exceeded",
        ]
    ] == ["100.00", "300.00", "250.00", "50.00"]
    assert [v["dish_id"] for v in info["alternatives"]] == [ids["dal"]]
    assert await read(client) == first
    rejected(await add(client, ids["dal"], budget=400), "BUDGET_AUTHORIZATION_REQUIRED")
    exact = (await add(client, ids["dal"], quantity=3)).json()
    assert exact["remaining_budget"] == "0.00" and exact["total"] == "250.00"
    rejected(await add(client, ids["dal"]), "BUDGET_EXCEEDED")
    assert await read(client) == exact
    assert (
        await add(client, ids["dal"], budget=400, authorize_budget_change=True)
    ).json()["active_budget"] == "400.00"


async def test_deadline_and_threshold(shop):
    client, ids = shop
    rejected(
        await add(client, ids["expensive"], budget=2500),
        "BUDGET_AUTHORIZATION_REQUIRED",
    )
    rejected(
        await add(client, ids["rice"], deliver_by="2026-01-01T12:12:59+05:30"),
        "ETA_EXCEEDED",
    )
    exact = (
        await add(
            client,
            ids["expensive"],
            budget=2500,
            authorize_budget_change=True,
            deliver_by="2026-01-01T12:13:00+05:30",
        )
    ).json()
    assert not exact["requires_extra_confirmation"] and exact["total"] == "2000.00"
    after = (
        await client.post(
            ITEMS + "/" + exact["items"][0]["item_id"] + "/replace",
            json={"dish_id": ids["premium"]},
        )
    ).json()
    assert after["total"] == "2000.01" and after["requires_extra_confirmation"]
    rejected(await add(client, ids["paneer"]), "ETA_EXCEEDED")


async def test_retry_and_stale(shop):
    client, ids = shop
    headers = {"Idempotency-Key": "one"}
    body = {"dish_id": ids["rice"], "expected_version": 0}
    first = await client.post(ITEMS, json=body, headers=headers)
    assert first.status_code == 200
    assert (await client.post(ITEMS, json=body, headers=headers)).json() == first.json()
    rejected(
        await client.post(ITEMS, json=body | {"quantity": 2}, headers=headers),
        "IDEMPOTENCY_CONFLICT",
    )
    rejected(await add(client, ids["dal"], expected_version=0), "CART_VERSION_CONFLICT")
    await login(client)
    second = await client.post(ITEMS, json=body, headers=headers)
    assert (
        second.status_code == 200
        and second.json()["cart_id"] != first.json()["cart_id"]
    )


async def test_changes_after_selection(shop, db):
    client, ids = shop
    first = (await add(client, ids["paneer"], quantity=2)).json()
    item = ITEMS + "/" + first["items"][0]["item_id"]
    await db.execute(
        sa.update(Dish).where(Dish.id == UUID(ids["paneer"])).values(price_paise=16000)
    )
    await db.commit()
    changed = await read(client)
    assert changed["total"] == "320.00" and changed["remaining_budget"] == "-20.00"
    assert not changed["eligible_for_checkout"] and changed["version"] == 1
    assert (await client.patch(item, json={"quantity": 1})).json()[
        "eligible_for_checkout"
    ]
    assert (
        await client.patch("/api/profile", json={"diet": "jain"})
    ).status_code == 200
    rejected(await client.patch(item, json={"quantity": 2}), "DIET_CONFLICT")
    assert not (await read(client))["eligible_for_checkout"]
    fixed = (await client.post(item + "/replace", json={"dish_id": ids["rice"]})).json()
    assert fixed["eligible_for_checkout"]
    await db.execute(
        sa.update(Dish).where(Dish.id == UUID(ids["rice"])).values(available=False)
    )
    await db.execute(
        sa.update(Restaurant)
        .where(Restaurant.name == "Kitchen")
        .values(available=False)
    )
    await db.commit()
    invalid = await read(client)
    assert {v["code"] for v in invalid["validation_issues"]} == {
        "RESTAURANT_CLOSED",
        "DISH_UNAVAILABLE",
    }
    assert invalid["total_quantity"] == 1 and not invalid["eligible_for_checkout"]
    assert not (await client.delete(ITEMS + "/" + fixed["items"][0]["item_id"])).json()[
        "items"
    ]


async def test_rollback_and_confirmation_invalidation(shop, db):
    client, ids = shop
    first = (await add(client, ids["rice"])).json()
    cid = UUID(first["cart_id"])
    uid = await db.scalar(sa.select(Cart.user_id).where(Cart.id == cid))
    confirmation = OrderConfirmation(
        user_id=uid,
        cart_id=cid,
        cart_version=1,
        token_digest=os.urandom(32),
        verified_total_paise=10000,
        additional_required=False,
        expires_at=datetime.now(UTC) + timedelta(days=1),
    )
    db.add(confirmation)
    await db.execute(
        sa.text(
            "ALTER TABLE twiggy.cart_items ADD CONSTRAINT simulate_failure CHECK (quantity<>2)"
        )
    )
    await db.commit()
    failed = await add(client, ids["rice"])
    assert failed.status_code == 500
    assert await read(client) == first
    await db.refresh(confirmation)
    assert confirmation.state == "pending"
    await db.commit()
    assert (await add(client, ids["dal"])).status_code == 200
    await db.refresh(confirmation)
    assert confirmation.state == "revoked"


async def test_suggestion_failure(shop, monkeypatch):
    client, ids = shop

    async def fail(*args, **kwargs):
        raise RuntimeError("unavailable")

    monkeypatch.setattr("app.services.cart.search", fail)
    rejected(await add(client, ids["nuts"]), "ALLERGEN_CONFLICT")
    assert not (await read(client))["items"]


async def test_concurrent_mutations(db):
    # Real commits are required for visibility across independent connections.
    engine = db.bind.engine
    settings = Settings(_env_file=None, app_env="test")
    now = datetime(2026, 1, 1, 12, tzinfo=IST)
    city = str(uuid4())
    owner = User(
        user_type="evaluation",
        profile=Profile(
            city=city, diet="veg", allergens=[], default_budget_paise=50000
        ),
    )
    parent = restaurant(city, city)
    rice = dish(parent, "rice")
    dal = dish(parent, "dal")
    async with AsyncSession(engine, expire_on_commit=False) as seed:
        seed.add_all([owner, parent, rice, dal])
        await seed.commit()
    user = Principal(user_id=owner.id, user_type="evaluation")

    async def race(*requests):
        gate = asyncio.Barrier(len(requests))

        async def worker(product, retry):
            async with (
                engine.connect() as conn,
                AsyncSession(conn, expire_on_commit=False) as session,
            ):
                await gate.wait()
                try:
                    return await cart_operation(
                        session,
                        user,
                        settings,
                        now,
                        "add",
                        Add(dish_id=product.id),
                        idempotency_key=retry,
                    )
                except CartError as exc:
                    return exc.code

        return await asyncio.gather(*(worker(*pair) for pair in requests))

    try:
        first = await race((rice, None), (rice, None))
        assert (
            sorted(r.version for r in first) == [1, 2]
            and first[0].cart_id == first[1].cart_id
        )
        more = await race((rice, None), (rice, None))
        assert sorted(r.total_quantity for r in more) == [3, 4]
        final = await race((rice, None), (dal, None))
        assert final.count("BUDGET_EXCEEDED") == 1
        winner = next(r for r in final if not isinstance(r, str))
        assert winner.version == 5 and winner.total == Decimal("500.00")
        async with AsyncSession(engine) as session:
            assert (
                await session.scalar(
                    sa.select(sa.func.count())
                    .select_from(Cart)
                    .where(Cart.user_id == owner.id)
                )
                == 1
            )
            await session.execute(
                sa.update(Profile)
                .where(Profile.user_id == owner.id)
                .values(default_budget_paise=70000)
            )
            await session.commit()
        retries = await race((rice, "retry"), (rice, "retry"))
        assert all(r.total_quantity == 6 and r.version == 6 for r in retries)
    finally:
        async with engine.begin() as conn:
            owned = sa.select(Cart.id).where(Cart.user_id == owner.id)
            await conn.execute(sa.delete(CartItem).where(CartItem.cart_id.in_(owned)))
            for model in (CartRequest, Cart, Profile):
                await conn.execute(sa.delete(model).where(model.user_id == owner.id))
            await conn.execute(sa.delete(User).where(User.id == owner.id))
            await conn.execute(sa.delete(Dish).where(Dish.restaurant_id == parent.id))
            await conn.execute(sa.delete(Restaurant).where(Restaurant.id == parent.id))


async def test_explicit_cap_survives_clearing(shop):
    client, ids = shop
    accepted = await add(client, ids["dal"], budget=100)
    assert accepted.status_code == 200
    cleared = (await client.delete(ROOT)).json()
    assert cleared["active_budget"] == "100.00" and cleared["version"] == 2
    rejected(await add(client, ids["paneer"]), "BUDGET_EXCEEDED")
    assert await read(client) == cleared


async def test_update_and_replace_budget_failure(shop):
    client, ids = shop
    initial = (await add(client, ids["rice"], quantity=2)).json()
    item = ITEMS + "/" + initial["items"][0]["item_id"]
    rejected(await client.patch(item, json={"quantity": 4}), "BUDGET_EXCEEDED")
    rejected(
        await client.post(
            item + "/replace", json={"dish_id": ids["paneer"], "quantity": 3}
        ),
        "BUDGET_EXCEEDED",
    )
    rejected(
        await client.patch(item, json={"quantity": 1, "expected_version": 0}),
        "CART_VERSION_CONFLICT",
    )
    assert await read(client) == initial


async def test_invalidated_allergen_metadata_and_corrective_removal(shop, db):
    client, ids = shop
    first = (await add(client, ids["rice"])).json()
    await db.execute(
        sa.update(Dish).where(Dish.id == UUID(ids["rice"])).values(allergens=[None])
    )
    await db.commit()
    view = await read(client)
    assert not view["eligible_for_checkout"]
    assert view["validation_issues"][0]["code"] == "ALLERGEN_DATA_UNKNOWN"
    assert view["items"][0]["allergens"] is None
    rejected(await add(client, ids["rice"]), "ALLERGEN_DATA_UNKNOWN")
    assert not (await client.delete(ITEMS + "/" + first["items"][0]["item_id"])).json()[
        "items"
    ]


async def test_eta_edit_and_card_add_use_locked_cart(shop, db):
    client, ids = shop
    rice = await db.get(Dish, UUID(ids["rice"]))
    rice.prep_minutes = 42  # fixture travel time is three minutes
    rice.price_paise = 27200
    await db.commit()

    async def edit(minutes, version):
        return await client.patch(
            ROOT, json={"max_eta_minutes": minutes, "expected_version": version}
        )

    first = (await edit(30, 0)).json()
    assert first["items"] == [] and first["max_eta_minutes"] == 30
    denied = await add(client, ids["rice"])
    rejected(denied, "ETA_EXCEEDED")
    assert "45 minutes" in denied.json()["error"]["message"]
    raised = (await edit(60, first["version"])).json()
    assert (await read(client))["max_eta_minutes"] == 60
    rejected(await edit(None, first["version"]), "CART_VERSION_CONFLICT")
    rejected(await add(client, ids["rice"], max_eta_minutes=90), "STALE_CONSTRAINTS")
    rejected(await add(client, ids["nuts"]), "ALLERGEN_CONFLICT")
    rejected(await add(client, ids["rice"], quantity=2), "BUDGET_EXCEEDED")
    added = (await add(client, ids["rice"], expected_version=raised["version"])).json()
    assert added["estimated_delivery_minutes"] == 45 and added["max_eta_minutes"] == 60
    preview = await client.post("/api/orders/preview")
    assert preview.status_code == 200
    assert preview.json()["estimated_delivery_minutes"] == 45
    assert (await read(client))["items"] == added["items"]
    rice.prep_minutes = 57
    await db.commit()
    assert (await read(client))["eligible_for_checkout"]
    rice.prep_minutes += 1
    await db.commit()
    cart = await read(client)
    assert cart["estimated_delivery_minutes"] == 61
    assert cart["validation_issues"][0]["code"] == "ETA_EXCEEDED"
    assert (
        await client.patch(ROOT, json={"expected_version": cart["version"]})
    ).json()["max_eta_minutes"] == 60
    removed = (await edit(None, cart["version"])).json()
    assert removed["max_eta_minutes"] is None and removed["eligible_for_checkout"]
    limited = (await edit(45, removed["version"])).json()
    cleared = (
        await client.delete(ROOT, params={"expected_version": limited["version"]})
    ).json()
    assert cleared["items"] == [] and cleared["max_eta_minutes"] is None
