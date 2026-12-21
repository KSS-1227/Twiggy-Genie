import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.ingestion.files import load
from app.ingestion.records import Dataset
from app.ingestion.store import ingest, stats, verify
from app.ingestion.synthetic import INJECTIONS, generate
from app.models import (
    Address,
    Base,
    Cart,
    CartItem,
    Dish,
    Order,
    OrderConfirmation,
    OrderItem,
    Restaurant,
    User,
)

FIXTURES = Path(__file__).resolve().parents[3] / "data" / "fixtures"


@pytest.fixture
async def db():
    url = os.getenv("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Supply a migrated disposable TEST_DATABASE_URL")
    target = sa.make_url(url)
    if (
        target.host != "127.0.0.1"
        or target.database not in {"twiggy_test", "twiggy_ci"}
        or target.query
        or target.drivername != "postgresql+asyncpg"
    ):
        pytest.fail("Refusing non-local test database")
    engine = create_async_engine(target, hide_parameters=True)
    try:
        async with engine.connect() as connection:
            transaction = await connection.begin()
            try:
                async with AsyncSession(
                    connection,
                    join_transaction_mode="create_savepoint",
                    expire_on_commit=False,
                ) as session:
                    yield session
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


async def insert(db, model, **values):
    return await db.scalar(sa.insert(model).values(**values).returning(model.id))


async def rejected(db, model, **values):
    with pytest.raises(IntegrityError), db.no_autoflush:
        async with db.begin_nested():
            await insert(db, model, **values)


async def test_migrated_private_schema(db):
    tables = set(
        (
            await db.scalars(
                sa.text(
                    "SELECT table_name FROM information_schema.tables WHERE table_schema='twiggy'"
                )
            )
        ).all()
    )
    assert tables == {t.name for t in Base.metadata.tables.values()}
    assert len(tables) == 13
    assert not await db.scalar(
        sa.text("SELECT has_schema_privilege('public','twiggy','usage')")
    )
    assert await db.scalar(sa.text("SELECT version_num FROM alembic_version"))


@pytest.mark.parametrize("fmt", ["csv", "json"])
async def test_import(db, fmt):
    data = load(FIXTURES, fmt)
    assert (await ingest(db, data))["inserted"] == 3
    assert (await ingest(db, data))["unchanged"] == 3
    restaurant = await db.scalar(sa.select(Restaurant))
    assert restaurant.description == INJECTIONS[0]
    dishes = list(await db.scalars(sa.select(Dish).order_by(Dish.external_id)))
    assert dishes[0].allergens == [] and dishes[1].allergens is None
    assert dishes[0].price_paise == 9950


async def test_transaction_rollback(db):
    async with db.begin():
        await db.execute(
            sa.text(
                "ALTER TABLE twiggy.dishes ADD CONSTRAINT test_rejection CHECK (external_id <> '002')"
            )
        )
    with pytest.raises(IntegrityError):
        await ingest(db, load(FIXTURES, "json"))
    counts = await stats(db)
    assert counts["restaurants"] == counts["dishes"] == 0


async def test_dry_run(db):
    report = await ingest(db, load(FIXTURES, "csv"), dry_run=True)
    assert report["dry_run"] and report["inserted"] == 3
    assert (await stats(db))["restaurants"] == 0


async def test_source_guard_and_retirement(db):
    data = load(FIXTURES, "json")
    await ingest(db, data)
    other = data.model_dump()
    for rows in other.values():
        for row in rows:
            row["source"] = "official"
    replacement = Dataset.model_validate(other)
    with pytest.raises(ValueError):
        await ingest(db, replacement)
    assert (await ingest(db, replacement, replace=True))["retired"] == 1
    assert (await stats(db))["source"] == "official"
    assert await db.scalar(sa.select(sa.func.count()).select_from(Restaurant)) == 2
    assert await db.scalar(sa.select(sa.func.count()).select_from(Dish)) == 4


async def test_full_import(db):
    data = generate()
    await ingest(db, data)
    assert (await ingest(db, data))["unchanged"] == 3120
    result = await verify(db)
    assert (
        result["restaurants"],
        result["dishes"],
        result["cities"],
        result["orphans"],
    ) == (120, 3000, 6, 0)
    assert result["unknown_allergens"] > 0


async def test_catalogue_constraints(db):
    data = load(FIXTURES, "json")
    r = data.restaurants[0].model_dump()
    rid = await insert(db, Restaurant, **r)
    await rejected(db, Restaurant, **r)
    for bad in ({"latitude": 91}, {"longitude": -181}, {"rating": 6}):
        await rejected(db, Restaurant, **(r | {"external_id": "different"} | bad))
    d = data.dishes[0].model_dump(exclude={"source", "restaurant_external_id"}) | {
        "restaurant_id": rid
    }
    for bad in (
        {"restaurant_id": uuid4()},
        {"price_paise": -1},
        {"prep_minutes": 0},
        {"diet": "unknown"},
        {"diet": None},
        {"diet": "nonveg"},
    ):
        await rejected(db, Dish, **(d | bad))
    await insert(db, Dish, **d)
    await rejected(db, Dish, **d)


async def test_cart_and_address(db):
    await ingest(db, load(FIXTURES, "json"))
    uid = await insert(db, User, user_type="evaluation")
    address = {
        "user_id": uid,
        "label": "Home",
        "details": "Sample",
        "city": "Pune",
        "latitude": 18,
        "longitude": 73,
        "is_default": True,
    }
    await insert(db, Address, **address)
    await rejected(db, Address, **address)
    cart = await insert(db, Cart, user_id=uid)
    await rejected(db, Cart, user_id=uid)
    await insert(db, Cart, user_id=uid, status="abandoned")
    item = {"cart_id": cart, "dish_id": await db.scalar(sa.select(Dish.id))}
    await rejected(db, CartItem, **item, quantity=0)
    await insert(db, CartItem, **item, quantity=2)
    await rejected(db, CartItem, **item, quantity=1)


async def test_confirmation_ownership_and_history(db):
    data = load(FIXTURES, "json")
    await ingest(db, data)
    uid = await insert(db, User, user_type="evaluation")
    other = await insert(db, User, user_type="regular")
    rid = await db.scalar(sa.select(Restaurant.id))
    dish = await db.scalar(sa.select(Dish).where(Dish.external_id == "001"))
    cart = await insert(db, Cart, user_id=uid, restaurant_id=rid)
    now = datetime.now(UTC)
    confirmation = {
        "cart_id": cart,
        "cart_version": 0,
        "token_digest": os.urandom(32),
        "verified_total_paise": 9950,
        "additional_required": False,
        "expires_at": now + timedelta(minutes=5),
        "state": "consumed",
        "consumed_at": now,
    }
    await rejected(db, OrderConfirmation, **confirmation, user_id=other)
    cid = await insert(db, OrderConfirmation, **confirmation, user_id=uid)
    await rejected(db, OrderConfirmation, **confirmation, user_id=uid)
    order = {
        "restaurant_id": rid,
        "confirmation_id": cid,
        "subtotal_paise": 9950,
        "total_paise": 9950,
        "address_snapshot": {"city": "Pune"},
        "estimated_delivery_at": now + timedelta(hours=1),
    }
    await rejected(db, Order, **order, user_id=other, reference="invalid")
    await rejected(
        db, Order, **order, user_id=uid, reference="invalid", status="FORGED"
    )
    oid = await insert(db, Order, **order, user_id=uid, reference="first")
    await rejected(db, Order, **order, user_id=uid, reference="second")
    await insert(
        db,
        OrderItem,
        order_id=oid,
        dish_id=dish.id,
        dish_name=dish.name,
        unit_price_paise=dish.price_paise,
        quantity=1,
        line_total_paise=9950,
        diet_snapshot={"diet": dish.diet},
    )
    await db.commit()
    data.dishes.pop()
    data.dishes[0].name = "Updated"
    data.dishes[0].price_paise = 12000
    assert (await ingest(db, data))["updated"] == 1
    item = await db.scalar(sa.select(OrderItem))
    assert item.dish_name == "Jeera Rice" and item.unit_price_paise == 9950
    assert (await stats(db))["dishes"] == 2
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            await db.execute(sa.delete(Dish).where(Dish.id == dish.id))
