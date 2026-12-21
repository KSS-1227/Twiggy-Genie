import hashlib
import re
import time
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from supabase_auth import AsyncGoTrueClient
from supabase_auth.errors import AuthApiError, AuthError, AuthRetryableError

from app.core.config import Settings
from app.db.session import get_session
from app.models import Profile, RevokedSession, User
from app.schemas.identity import Principal


def unauthorized():
    return HTTPException(401, headers={"WWW-Authenticate": "Bearer"})


def digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def issuer(settings: Settings) -> str:
    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise HTTPException(503)
    url = settings.supabase_url.get_secret_value().rstrip("/")
    if not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]+)?", url):
        raise HTTPException(503)
    return url + "/auth/v1"


@asynccontextmanager
async def provider(settings: Settings):
    # The SDK mutates session state, so never share an instance between callers.
    client = AsyncGoTrueClient(
        url=issuer(settings),
        headers={"apikey": settings.supabase_publishable_key.get_secret_value()},
        auto_refresh_token=False,
        persist_session=False,
    )
    try:
        yield client
    except AuthRetryableError:
        raise HTTPException(503) from None
    except AuthApiError as exc:
        if exc.status == 429 or exc.status >= 500:
            raise HTTPException(429 if exc.status == 429 else 503) from None
        if exc.code == "email_not_confirmed":
            raise HTTPException(403) from None
        raise unauthorized() from None
    except AuthError:
        raise unauthorized() from None
    finally:
        await client.close()


async def verify(client: AsyncGoTrueClient, settings: Settings, token: str):
    try:
        if jwt.get_unverified_header(token).get("alg") not in {
            "ES256",
            "RS256",
            "HS256",
        }:
            raise unauthorized()
        # SDK verifies against project JWKS or the Auth server for symmetric keys.
        result = await client.get_claims(token)
        if not result:
            raise unauthorized()
        claims = result["claims"]
        if (
            claims["iss"] != issuer(settings)
            or claims["aud"] != "authenticated"
            or claims["role"] != "authenticated"
            or type(claims["exp"]) is not int
            or claims["exp"] <= time.time()
            or claims.get("nbf", 0) > time.time()
        ):
            raise unauthorized()
        subject = UUID(claims["sub"])
        sid = UUID(claims["session_id"])
        verified = await client.get_user(token)
        if not verified or UUID(str(verified.user.id)) != subject:
            raise unauthorized()
        if not verified.user.email_confirmed_at:
            raise HTTPException(403)
        return subject, sid
    except (
        jwt.PyJWTError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OverflowError,
    ):
        raise unauthorized() from None


async def regular(
    db: AsyncSession, settings: Settings, client: AsyncGoTrueClient, token: str
) -> Principal:
    subject, sid = await verify(client, settings, token)
    if await db.get(RevokedSession, sid):
        raise unauthorized()
    user = await db.scalar(select(User).where(User.supabase_id == subject))
    if user is None:
        await db.execute(
            insert(User)
            .values(supabase_id=subject, user_type="regular")
            .on_conflict_do_nothing(index_elements=[User.supabase_id])
        )
        user = await db.scalar(select(User).where(User.supabase_id == subject))
    if not user or not user.active or user.user_type != "regular":
        raise HTTPException(403)
    if not await db.scalar(select(Profile.id).where(Profile.user_id == user.id)):
        await db.execute(
            insert(Profile)
            .values(user_id=user.id)
            .on_conflict_do_nothing(index_elements=[Profile.user_id])
        )
    return Principal(
        user_id=user.id, user_type="regular", session_id=sid, email_verified=True
    )


async def authenticate(db: AsyncSession, settings: Settings, token: str) -> Principal:
    if token.startswith("ev_"):
        if not settings.eval_enabled or not re.fullmatch(
            r"ev_[a-zA-Z0-9_-]{43}", token
        ):
            raise unauthorized()
        user = await db.scalar(
            select(User).where(
                User.eval_digest == digest(token),
                User.eval_expires_at > func.clock_timestamp(),
                User.user_type == "evaluation",
                User.supabase_id.is_(None),
            )
        )
        if user is None:
            raise unauthorized()
        if not user.active:
            raise HTTPException(403)
        return Principal(user_id=user.id, user_type="evaluation")
    if len(token) > 8192 or token.count(".") != 2:
        raise unauthorized()
    async with provider(settings) as client:
        return await regular(db, settings, client, token)


async def bearer(
    request: Request,
    authorization: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
) -> str:
    if not authorization or len(request.headers.getlist("authorization")) != 1:
        raise unauthorized()
    return authorization.credentials


Bearer = Annotated[str, Depends(bearer)]
DB = Annotated[AsyncSession, Depends(get_session)]


async def principal(request: Request, token: Bearer, db: DB) -> Principal:
    identity = await authenticate(db, request.app.state.settings, token)
    await db.commit()
    return identity


Current = Annotated[Principal, Depends(principal)]
