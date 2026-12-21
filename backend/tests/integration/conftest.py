import os

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine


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
