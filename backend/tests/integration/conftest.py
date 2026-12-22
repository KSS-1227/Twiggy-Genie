import os
from datetime import datetime

import httpx
import pytest
import sqlalchemy as sa
from asgi_lifespan import LifespanManager
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.api.routes.orders import order_clock
from app.core.config import Settings
from app.db.session import get_session
from app.main import create_app
from app.services.delivery import IST, clock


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


@pytest.fixture
def instant():
    return [datetime(2026, 1, 1, 12, tzinfo=IST)]


@pytest.fixture
async def api(db, instant):
    app = create_app(
        Settings(
            _env_file=None,
            app_env="test",
            eval_enabled=True,
            supabase_url="https://project.example",
            supabase_publishable_key="test-public",
        )
    )

    async def session():
        async with AsyncSession(
            db.bind, join_transaction_mode="create_savepoint", expire_on_commit=False
        ) as s:
            yield s

    app.dependency_overrides[get_session] = session
    app.dependency_overrides[clock] = lambda: instant[0]
    app.dependency_overrides[order_clock] = lambda: lambda: instant[0]
    async with (
        LifespanManager(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client,
    ):
        yield client, app.state.settings
