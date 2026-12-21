from collections.abc import AsyncIterator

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
        url = make_url(secret.get_secret_value())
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
        postgres_url(secret), pool_pre_ping=True, hide_parameters=True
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
