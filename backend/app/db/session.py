from collections.abc import AsyncIterator
from urllib.parse import quote

from fastapi import HTTPException, Request
from pydantic import SecretStr
from sqlalchemy import URL, MetaData, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    metadata = MetaData(schema="twiggy")


def postgres_url(secret: SecretStr) -> URL:
    try:
        raw = secret.get_secret_value()
        scheme, sep, rest = raw.partition("://")
        credentials, at, target = rest.rpartition("@")
        if sep and at and "@" in credentials and "@" not in rest.partition("/")[2]:
            raw = (
                scheme
                + sep
                + credentials.replace("@", quote("@", safe=""))
                + at
                + target
            )
        url = make_url(raw)
        if (
            url.drivername in ("postgresql", "postgresql+asyncpg")
            and url.host
            and url.database
        ):
            return url.set(drivername="postgresql+asyncpg")
    except (ValueError, ArgumentError):
        raise ValueError("Invalid PostgreSQL configuration") from None
    raise ValueError("Invalid PostgreSQL configuration")


def create_engine(secret: SecretStr) -> AsyncEngine:
    return create_async_engine(
        postgres_url(secret),
        pool_size=3,
        max_overflow=5,
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"statement_cache_size": 0},  # Required for pgbouncer transaction pooler
    )


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    engine = request.app.state.engine
    if engine is None:
        raise HTTPException(503)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        try:
            yield session
        except BaseException:
            await session.rollback()
            raise

