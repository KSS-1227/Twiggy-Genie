import asyncio

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import create_async_engine

import app.models  # noqa: F401
from app.core.config import Settings
from app.db.session import Base, postgres_url

settings = Settings()
target = settings.migration_database_url or settings.database_url
if not target and not context.is_offline_mode():
    raise RuntimeError("Configure MIGRATION_DATABASE_URL or DATABASE_URL")
url = postgres_url(target) if target else "postgresql+asyncpg://"


def migrate(connection=None):
    context.configure(
        connection=connection,
        url=url,
        target_metadata=Base.metadata,
        include_schemas=True,
        include_name=lambda name, kind, parents: kind != "schema" or name == "twiggy",
        literal_binds=context.is_offline_mode(),
    )
    with context.begin_transaction():
        context.run_migrations()


async def online():
    engine = create_async_engine(url, poolclass=pool.NullPool)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(migrate)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    migrate()
else:
    asyncio.run(online())
