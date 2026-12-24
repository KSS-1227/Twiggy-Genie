import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.main import logger
from app.models import (
    STATUSES,
    Address,
    Cart,
    CartItem,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusHistory,
    Profile,
    Restaurant,
    User,
)
from app.schemas.cart import Add
from app.schemas.identity import Principal
from app.services import checkout, lifecycle, orders
from app.services.cart import cart_operation
from app.services.identity import digest

ORDERS = "/api/orders"
PREVIEW = ORDERS + "/preview"
EXTRA = ORDERS + "/confirm-extra"
ADDRESS = {
    "label": "Home",
    "details": "Flat 9",
    "city": "Mumbai",
    "latitude": 19.01,
    "longitude": 73,
}


def product(price=15000):
    r = Restaurant(
        source="synthetic",
        external_id=str(uuid4()),
        name="Basil Kitchen",
        city="Mumbai",
        latitude=19,
        longitude=73,
        cuisines=["Indian"],
        available=True,
    )
    return Dish(
        restaurant=r,
        external_id="D",
        name="Paneer Tikka",
        category="Meal",
        price_paise=price,
        diet="veg",
        allergens=["dairy"],
        jain=False,
        available=True,
        prep_minutes=12,
    )


async def login(client):
    r = await client.post(
        "/api/eval/token",
        json={
            "city": "Mumbai",
            "diet": "veg",
            "allergens": ["peanuts"],
            "budget": 3000,
        },
    )
    assert r.status_code == 200
    client.headers["Authorization"] = "Bearer " + r.json()["token"]


@pytest.fixture
async def shop(api, db):
    client, settings = api
    settings.city_references = {"Mumbai": (19.01, 73)}
    d = product()
    db.add(d)
    await db.commit()
    await login(client)
    return client, d


async def add(c, d):
    r = await c.post("/api/cart/items", json={"dish_id": str(d.id)})
    assert r.status_code == 200, r.text
    return r.json()


async def preview(c, d):
    await add(c, d)
    r = await c.post(PREVIEW)
    assert r.status_code == 200, r.text
    return {"confirmation_id": r.json()["confirmation_id"]}


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def error(response, code, status=409):
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code


async def test_complete_flow(shop, db, caplog):
    c, d = shop
    found = ok(await c.get("/api/restaurants", params={"q": "paneer"}))
    assert found["total"] == 1
    dish_id = found["items"][0]["recommended_dish"]["dish_id"]
    assert dish_id == str(d.id)
    cart = ok(await c.post("/api/cart/items", json={"dish_id": dish_id, "quantity": 2}))
    logger.addHandler(caplog.handler)
    try:
        quote = ok(await c.post(PREVIEW))
        assert quote["cart_version"] == cart["version"] and quote["total"] == "300.00"
        assert quote["delivery_destination"]["simulated"]
        assert (
            quote["estimated_delivery_minutes"] == 15
            and quote["confirmation_status"] == "READY"
        )
        token = quote["confirmation_id"]
        payload = {"confirmation_id": token}
        placed = ok(await c.post(ORDERS, json=payload))
        assert placed["status"] == "PLACED" and placed["can_cancel"]
        assert placed["items"][0]["quantity"] == 2
        assert [e["status"] for e in placed["timeline"]] == ["PLACED"]
        path = ORDERS + "/" + placed["order_id"]
        assert ok(await c.get(path + "/track")) == placed
        assert ok(await c.get(path)) == placed
        assert ok(await c.get(ORDERS))["items"] == [placed]
        assert not ok(await c.get("/api/cart"))["items"]
        error(await c.post(ORDERS, json=payload), "CONFIRMATION_ALREADY_USED")
        assert token not in caplog.text and token not in str(placed)
        confirmation = await db.scalar(
            sa.select(OrderConfirmation).where(
                OrderConfirmation.token_digest == digest(token)
            )
        )
        assert confirmation.state == "consumed" and token not in str(
            confirmation.preview_snapshot
        )
        assert (
            await db.scalar(
                sa.select(sa.func.count())
                .select_from(Order)
                .where(Order.confirmation_id == confirmation.id)
            )
            == 1
        )
    finally:
        logger.removeHandler(caplog.handler)


async def test_requires_proof(shop):
    c, d = shop
    error(await c.post(PREVIEW), "EMPTY_CART")
    cart = await add(c, d)
    for body in ({}, {"cart_id": cart["cart_id"]}):
        error(await c.post(ORDERS, json=body), "CONFIRMATION_REQUIRED", 422)
    error(await c.post(ORDERS), "CONFIRMATION_REQUIRED", 422)
    error(
        await c.post(ORDERS, json={"confirmation_id": "fabricated"}),
        "INVALID_CONFIRMATION",
        404,
    )
    c.headers.clear()
    assert (await c.post(PREVIEW)).status_code == 401
    assert (await c.get(ORDERS)).status_code == 401


async def test_regular_checkout_address_requirement_and_retry(shop, api, db):
    _, d = shop
    d.price_paise = 22800
    await db.commit()
    _, settings = api
    now = lambda: datetime.now(UTC)
    account = User(user_type="regular", supabase_id=uuid4())
    db.add(account)
    await db.flush()
    account.profile = Profile(
        city="Mumbai", diet="veg", allergens=["peanuts"], default_budget_paise=30000
    )
    await db.commit()
    user_id = account.id
    user = Principal(user_id=user_id, user_type="regular")
    await cart_operation(
        db, user, settings, now(), "add", Add(dish_id=d.id)
    )

    with pytest.raises(orders.OrderError) as missing:
        await checkout.preview(db, user, settings, now)
    assert missing.value.code == "DELIVERY_ADDRESS_REQUIRED"
    assert await db.scalar(sa.select(sa.func.count()).select_from(Order)) == 0

    address = Address(
        user_id=user_id,
        label="Home",
        details="Flat 9",
        city="Mumbai",
        latitude=19.01,
        longitude=73.0,
        is_default=True,
    )
    db.add(address)
    await db.commit()
    quote = await checkout.preview(db, user, settings, now)
    address.details = "Flat 10"
    await db.commit()
    with pytest.raises(orders.OrderError) as stale:
        await checkout.place(
            db, user, settings, now, quote.confirmation_id, "stale-address"
        )
    assert stale.value.code == "DELIVERY_DETAILS_CHANGED"
    assert await db.scalar(sa.select(sa.func.count()).select_from(Order)) == 0

    quote = await checkout.preview(db, user, settings, now)
    first = await checkout.place(
        db, user, settings, now, quote.confirmation_id, "interrupted-request"
    )
    retry = await checkout.place(
        db, user, settings, now, quote.confirmation_id, "interrupted-request"
    )
    assert first.order_id == retry.order_id and retry.status == "PLACED"
    count = await db.scalar(
        sa.select(sa.func.count()).select_from(Order).where(Order.user_id == user_id)
    )
    assert count == 1


async def test_expiry_and_replacement(shop, instant):
    c, d = shop
    old = await preview(c, d)
    fresh = {"confirmation_id": ok(await c.post(PREVIEW))["confirmation_id"]}
    error(await c.post(ORDERS, json=old), "INVALID_CONFIRMATION", 404)
    instant[0] += timedelta(seconds=300)
    error(await c.post(ORDERS, json=fresh), "CONFIRMATION_EXPIRED")
    fresh = {"confirmation_id": ok(await c.post(PREVIEW))["confirmation_id"]}
    await add(c, d)
    error(await c.post(ORDERS, json=fresh), "CART_CHANGED")


async def test_owner_isolation(shop):
    c, d = shop
    payload = await preview(c, d)
    owner = c.headers["Authorization"]
    await login(c)
    other = c.headers["Authorization"]
    error(await c.post(ORDERS, json=payload), "INVALID_CONFIRMATION", 404)
    error(
        await c.post(EXTRA, json=payload | {"acknowledged_total": 150}),
        "INVALID_CONFIRMATION",
        404,
    )
    c.headers["Authorization"] = owner
    order = ok(await c.post(ORDERS, json=payload))
    c.headers["Authorization"] = other
    assert not ok(await c.get(ORDERS))["items"]
    path = ORDERS + "/" + order["order_id"]
    for r in (
        await c.get(path),
        await c.get(path + "/track"),
        await c.post(path + "/cancel"),
    ):
        error(r, "ORDER_NOT_FOUND", 404)


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ("price", "PRICE_CHANGED"),
        ("allergy", "ALLERGEN_CONFLICT"),
        ("profile", "CHECKOUT_VALIDATION_FAILED"),
        ("closed", "RESTAURANT_CLOSED"),
        ("unavailable", "DISH_UNAVAILABLE"),
        ("destination", "DELIVERY_DETAILS_CHANGED"),
        ("prep", "CHECKOUT_VALIDATION_FAILED"),
        ("budget", "BUDGET_EXCEEDED"),
    ],
)
async def test_revalidation(shop, db, change, code):
    c, d = shop
    payload = await preview(c, d)
    if change == "allergy":
        ok(await c.patch("/api/profile", json={"allergens": ["milk"]}))
    elif change == "profile":
        ok(await c.patch("/api/profile", json={"allergens": ["soy"]}))
    elif change == "budget":
        ok(await c.patch("/api/profile", json={"default_budget": 100}))
    elif change == "destination":
        assert (await c.post("/api/addresses", json=ADDRESS)).status_code == 201
    else:
        if change == "closed":
            d.restaurant.available = False
        if change == "price":
            d.price_paise += 1
        if change == "unavailable":
            d.available = False
        if change == "prep":
            d.prep_minutes += 1
        await db.commit()
    error(await c.post(ORDERS, json=payload), code)
    assert not ok(await c.get(ORDERS))["items"]
    assert ok(await c.get("/api/cart"))["total_quantity"] == 1


async def test_high_value(shop, db):
    c, d = shop
    d.price_paise = 200000
    await db.commit()
    first = await preview(c, d)
    assert ok(await c.post(ORDERS, json=first))["total"] == "2000.00"
    d.price_paise = 200001
    await db.commit()
    payload = await preview(c, d)
    error(await c.post(ORDERS, json=payload), "EXTRA_CONFIRMATION_REQUIRED")
    for extra in (
        {"force": True},
        {"skip_confirmation": True},
        {"total": 1},
        {"status": "DELIVERED"},
    ):
        assert (await c.post(ORDERS, json=payload | extra)).status_code == 422
    error(
        await c.post(EXTRA, json=payload | {"acknowledged_total": 2000}),
        "TOTAL_MISMATCH",
    )
    error(await c.post(ORDERS, json=payload), "EXTRA_CONFIRMATION_REQUIRED")
    ack = ok(await c.post(EXTRA, json=payload | {"acknowledged_total": "2000.01"}))
    assert ack["confirmation_status"] == "READY"
    assert ok(await c.post(ORDERS, json=payload))["total"] == "2000.01"
    page = ok(await c.get(ORDERS, params={"page_size": 1, "page": 2}))
    assert page["total"] == page["total_pages"] == 2 and len(page["items"]) == 1


async def test_retry_and_immutable_snapshot(shop, db):
    c, d = shop
    payload = await preview(c, d)
    headers = {"Idempotency-Key": "order-1"}
    order = ok(await c.post(ORDERS, json=payload, headers=headers))
    d.name = "Changed"
    d.restaurant.name = "Changed"
    d.price_paise = 200
    d.allergens = []
    await db.commit()
    assert ok(await c.post(ORDERS, json=payload, headers=headers)) == order
    assert ok(await c.get(ORDERS))["items"] == [order]
    error(
        await c.post(ORDERS, json={"confirmation_id": "different"}, headers=headers),
        "IDEMPOTENCY_CONFLICT",
    )
    error(
        await c.post(ORDERS, json=payload, headers={"Idempotency-Key": "other"}),
        "CONFIRMATION_ALREADY_USED",
    )


async def test_atomic_rollback(shop, db):
    c, d = shop
    payload = await preview(c, d)
    await db.execute(
        sa.text(
            "ALTER TABLE twiggy.order_status_history ADD CONSTRAINT simulate_failure CHECK (new_status <> 'PLACED') NOT VALID"
        )
    )
    await db.commit()
    assert (await c.post(ORDERS, json=payload)).status_code == 500
    assert not ok(await c.get(ORDERS))["items"]
    assert ok(await c.get("/api/cart"))["items"]
    await db.execute(
        sa.text(
            "ALTER TABLE twiggy.order_status_history DROP CONSTRAINT simulate_failure"
        )
    )
    await db.commit()
    assert ok(await c.post(ORDERS, json=payload))["status"] == "PLACED"


@pytest.mark.parametrize("elapsed", [0, 15, 35, 70, 120])
async def test_cancellation_window(shop, instant, elapsed):
    c, d = shop
    payload = await preview(c, d)
    order = ok(await c.post(ORDERS, json=payload))
    path = ORDERS + "/" + order["order_id"]
    instant[0] += timedelta(seconds=elapsed)
    r = await c.post(path + "/cancel", json={"reason": "Change of plans"})
    if elapsed >= 35:
        error(r, "ORDER_NOT_CANCELLABLE")
    else:
        cancelled = ok(r)
        assert cancelled["status"] == "CANCELLED" and not cancelled["can_cancel"]
        assert cancelled["cancellation_reason"] == "Change of plans"
        assert cancelled["timeline"][-1]["previous_status"] == (
            "PLACED" if elapsed == 0 else "ACCEPTED"
        )
        error(await c.post(path + "/cancel"), "ORDER_ALREADY_CANCELLED")
        assert ok(await c.get(path)) == cancelled
    assert not ok(await c.get("/api/cart"))["items"]


@pytest.fixture
async def committed(db, instant):
    # Independent connections require committed setup in the verified local test DB.
    engine = db.bind.engine
    settings = Settings(_env_file=None, app_env="test", order_worker_enabled=False)
    owner = User(
        user_type="evaluation",
        profile=Profile(
            city="Mumbai", diet="veg", allergens=[], default_budget_paise=30000
        ),
    )
    dish = product()
    async with AsyncSession(engine, expire_on_commit=False) as seed:
        seed.add_all([owner, dish])
        await seed.commit()
    user = Principal(user_id=owner.id, user_type="evaluation")

    def timer():
        return instant[0]

    try:
        async with AsyncSession(engine) as session:
            await cart_operation(
                session, user, settings, timer(), "add", Add(dish_id=dish.id)
            )
            async with session.begin():
                result = await checkout.preview(session, user, settings, timer)
        yield engine, user, settings, timer, result.confirmation_id
    finally:
        async with engine.begin() as conn:
            owned = sa.select(Order.id).where(Order.user_id == owner.id)
            for model in (OrderStatusHistory, OrderItem):
                await conn.execute(sa.delete(model).where(model.order_id.in_(owned)))
            await conn.execute(sa.delete(Order).where(Order.user_id == owner.id))
            await conn.execute(
                sa.delete(OrderConfirmation).where(
                    OrderConfirmation.user_id == owner.id
                )
            )
            carts = sa.select(Cart.id).where(Cart.user_id == owner.id)
            await conn.execute(sa.delete(CartItem).where(CartItem.cart_id.in_(carts)))
            for model in (Cart, Profile):
                await conn.execute(sa.delete(model).where(model.user_id == owner.id))
            await conn.execute(sa.delete(User).where(User.id == owner.id))
            await conn.execute(sa.delete(Dish).where(Dish.id == dish.id))
            await conn.execute(
                sa.delete(Restaurant).where(Restaurant.id == dish.restaurant_id)
            )


@pytest.mark.parametrize("retry", [None, "shared-retry"])
async def test_parallel_place(committed, retry):
    engine, user, settings, timer, token = committed
    barrier = asyncio.Barrier(2)

    async def place_once():
        async with (
            engine.connect() as conn,
            AsyncSession(conn) as session,
            session.begin(),
        ):
            await barrier.wait()
            return await checkout.place(session, user, settings, timer, token, retry)

    results = await asyncio.gather(place_once(), place_once(), return_exceptions=True)
    if retry:
        assert results[0].order_id == results[1].order_id
    else:
        assert [x.code for x in results if isinstance(x, orders.OrderError)] == [
            "CONFIRMATION_ALREADY_USED"
        ]
    async with AsyncSession(engine) as s:
        page = await orders.history(s, user.user_id, timer(), settings, 1, 10)
        assert page.total == 1 and len(page.items[0].timeline) == 1


async def place_committed(committed):
    engine, user, settings, timer, token = committed
    async with AsyncSession(engine) as s, s.begin():
        return await checkout.place(s, user, settings, timer, token)


async def test_catch_up_and_worker_competition(committed, instant):
    engine, user, settings, timer, _ = committed
    order = await place_committed(committed)
    start = instant[0]
    instant[0] += timedelta(seconds=14)
    assert not await lifecycle.run_due(engine, settings, timer())
    instant[0] += timedelta(seconds=1)
    events = await lifecycle.run_due(engine, settings, timer())
    assert [e.status for e in events] == ["ACCEPTED"]
    # Dispose the pool and simulate a process restart after all remaining deadlines.
    await engine.dispose()
    instant[0] += timedelta(seconds=200)
    batches = await asyncio.gather(
        *(lifecycle.run_due(engine, settings, timer()) for _ in range(2))
    )
    assert sum(map(len, batches)) == 3
    assert not await lifecycle.run_due(engine, settings, timer())
    async with AsyncSession(engine) as s:
        view = await orders.detail(s, user.user_id, order.order_id, timer(), settings)
        assert view.status == "DELIVERED" and not view.can_cancel
        assert [e.status for e in view.timeline] == list(STATUSES[:5])
        assert [e.previous_status for e in view.timeline] == [None, *STATUSES[:4]]
        assert [e.timestamp for e in view.timeline] == [
            start + timedelta(seconds=n) for n in (0, 15, 35, 70, 120)
        ]
        assert view.updated_at == view.timeline[-1].timestamp
        with pytest.raises(orders.OrderError, match="Cancellation"):
            await orders.cancel(s, user.user_id, order.order_id, None, timer, settings)


@pytest.mark.parametrize("seconds", [20, 35])
async def test_cancel_worker_race(committed, instant, seconds):
    engine, user, settings, timer, _ = committed
    order = await place_committed(committed)
    instant[0] += timedelta(seconds=seconds)
    gate = asyncio.Barrier(2)

    async def cancel():
        async with AsyncSession(engine) as session, session.begin():
            await gate.wait()
            return await orders.cancel(
                session, user.user_id, order.order_id, None, timer, settings
            )

    async def poll():
        await gate.wait()
        return await lifecycle.run_due(engine, settings, timer())

    result, events = await asyncio.gather(cancel(), poll(), return_exceptions=True)
    assert isinstance(events, list)
    if seconds == 20:
        assert result.status == "CANCELLED"
    else:
        assert (
            isinstance(result, orders.OrderError)
            and result.code == "ORDER_NOT_CANCELLABLE"
        )
    instant[0] += timedelta(minutes=5)
    await lifecycle.run_due(engine, settings, timer())
    async with AsyncSession(engine) as session:
        view = await orders.detail(
            session, user.user_id, order.order_id, timer(), settings
        )
        expected = (
            ["PLACED", "ACCEPTED", "CANCELLED"] if seconds == 20 else list(STATUSES[:5])
        )
        assert [
            e.status for e in view.timeline
        ] == expected and view.status == expected[-1]


async def test_ack_revalidates_and_expires(shop, db, instant):
    client, dish = shop
    dish.price_paise = 210000
    await db.commit()
    payload = await preview(client, dish)
    body = payload | {"acknowledged_total": 2100}
    dish.price_paise = 210001
    await db.commit()
    error(await client.post(EXTRA, json=body), "PRICE_CHANGED")
    instant[0] += timedelta(minutes=5)
    error(await client.post(EXTRA, json=body), "CONFIRMATION_EXPIRED")


async def test_saved_address_change(shop):
    c, d = shop
    addr = await c.post("/api/addresses", json=ADDRESS)
    assert addr.status_code == 201
    payload = await preview(c, d)
    ok(
        await c.patch(
            "/api/addresses/" + addr.json()["id"], json={"details": "Flat 10"}
        )
    )
    error(await c.post(ORDERS, json=payload), "DELIVERY_DETAILS_CHANGED")
    fresh = ok(await c.post(PREVIEW))
    assert not fresh["delivery_destination"]["simulated"]
    placed = ok(
        await c.post(ORDERS, json={"confirmation_id": fresh["confirmation_id"]})
    )
    assert placed["delivery_destination"]["details"] == "Flat 10"


async def test_lifespan_worker(committed, instant, monkeypatch):
    import os

    from app.main import create_app

    placed = await place_committed(committed)
    instant[0] += timedelta(seconds=120)
    app = create_app(
        Settings(
            _env_file=None, app_env="test", database_url=os.environ["TEST_DATABASE_URL"]
        )
    )
    real_run = lifecycle.run_due
    completed = asyncio.Event()
    tasks = []

    async def observe(engine, settings, now):
        tasks.append(asyncio.current_task())
        events = await real_run(engine, settings, now)
        if any(
            e.order_id == placed.order_id and e.status == "DELIVERED" for e in events
        ):
            completed.set()
        return events

    monkeypatch.setattr(lifecycle, "clock", lambda: instant[0])
    monkeypatch.setattr(lifecycle, "run_due", observe)
    async with app.router.lifespan_context(app):
        await asyncio.wait_for(completed.wait(), timeout=5)
    assert tasks[0].done()


async def test_delivery_deadline_rechecked(shop, instant):
    client, dish = shop
    deadline = (instant[0] + timedelta(minutes=15)).isoformat()
    ok(
        await client.post(
            "/api/cart/items", json={"dish_id": str(dish.id), "deliver_by": deadline}
        )
    )
    token = ok(await client.post(PREVIEW))["confirmation_id"]
    instant[0] += timedelta(seconds=1)
    error(await client.post(ORDERS, json={"confirmation_id": token}), "ETA_EXCEEDED")


async def test_changed_default_location_recalculates_eta_and_keeps_limit(shop):
    client, dish = shop
    searched = ok(
        await client.get(
            f"/api/dishes/{dish.id}", params={"max_eta_minutes": 30}
        )
    )
    assert searched["location_source"] == "city_reference"
    assert searched["eta_minutes"] <= 30

    added = ok(
        await client.post(
            "/api/cart/items",
            json={"dish_id": str(dish.id), "max_eta_minutes": 30},
        )
    )
    assert added["estimated_delivery_minutes"] <= 30
    address = await client.post(
        "/api/addresses",
        json=ADDRESS | {"latitude": 19.0, "longitude": 73.1},
    )
    assert address.status_code == 201

    cart = ok(await client.get("/api/cart"))
    assert cart["location_source"] == "address"
    assert cart["estimated_delivery_minutes"] > 30
    searched_after_address = ok(
        await client.get(
            f"/api/dishes/{dish.id}", params={"max_eta_minutes": 60}
        )
    )
    assert searched_after_address["location_source"] == "address"
    assert searched_after_address["eta_minutes"] == cart["estimated_delivery_minutes"]
    preview_response = await client.post(ORDERS + "/preview")
    assert preview_response.status_code == 409
    error_payload = preview_response.json()["error"]
    assert error_payload["code"] == "ETA_EXCEEDED"
    assert error_payload["details"]["estimated_delivery_minutes"] == cart[
        "estimated_delivery_minutes"
    ]
    assert error_payload["details"]["eta_limit_minutes"] == 30


async def test_equal_total_price_swap(shop, db):
    client, dish = shop
    second = Dish(
        restaurant=dish.restaurant,
        external_id="side",
        name="Lassi",
        price_paise=5000,
        category="drink",
        diet="veg",
        allergens=["dairy"],
        available=True,
        prep_minutes=4,
    )
    db.add(second)
    await db.commit()
    await add(client, second)
    payload = await preview(client, dish)
    dish.price_paise -= 1
    second.price_paise += 1
    await db.commit()
    error(await client.post(ORDERS, json=payload), "PRICE_CHANGED")


async def test_database_rejects_purchase_edits(shop, db):
    c, d = shop
    payload = await preview(c, d)
    order = ok(await c.post(ORDERS, json=payload))
    oid = order["order_id"]
    for statement in (
        sa.update(OrderItem)
        .where(OrderItem.order_id == oid)
        .values(dish_name="Changed"),
        sa.update(Order).where(Order.id == oid).values(address_snapshot={}),
    ):
        with pytest.raises(sa.exc.IntegrityError):
            async with db.begin_nested():
                await db.execute(statement)
    await db.commit()
    assert ok(await c.get(ORDERS + "/" + oid)) == order
