import secrets
import time
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert

from app.core.money import to_paise
from app.models import Profile, RevokedSession, User
from app.schemas.identity import (
    Credentials,
    Evaluation,
    Principal,
    Refresh,
    SessionResult,
    TokenResult,
)
from app.services.identity import (
    DB,
    Bearer,
    Current,
    digest,
    provider,
    regular,
    unauthorized,
)

router = APIRouter(prefix="/api", tags=["Identity"])


async def session_response(result, db, settings, client, signup=False):
    session = result.session
    if not session:
        if signup:
            return SessionResult(verification_required=True)
        raise unauthorized()
    identity = await regular(db, settings, client, session.access_token)
    response = SessionResult(
        verification_required=False,
        access_token=session.access_token,
        refresh_token=session.refresh_token,
        expires_in=session.expires_in,
        user=identity,
    )
    await db.commit()
    return response


def credentials(payload: Credentials):
    return {
        "email": str(payload.email),
        "password": payload.password.get_secret_value(),
    }


@router.post("/auth/signup", response_model_exclude_none=True)
async def signup(payload: Credentials, request: Request, db: DB) -> SessionResult:
    settings = request.app.state.settings
    async with provider(settings) as client:
        result = await client.sign_up(credentials(payload))
        return await session_response(result, db, settings, client, signup=True)


@router.post("/auth/login")
async def login(payload: Credentials, request: Request, db: DB) -> SessionResult:
    settings = request.app.state.settings
    async with provider(settings) as client:
        result = await client.sign_in_with_password(credentials(payload))
        return await session_response(result, db, settings, client)


@router.post("/auth/refresh")
async def refresh(payload: Refresh, request: Request, db: DB) -> SessionResult:
    settings = request.app.state.settings
    async with provider(settings) as client:
        result = await client.refresh_session(payload.refresh_token.get_secret_value())
        return await session_response(result, db, settings, client)


@router.get("/auth/me")
async def me(user: Current) -> Principal:
    return user


@router.post("/auth/logout", status_code=204)
async def logout(request: Request, user: Current, token: Bearer, db: DB):
    if user.user_type != "regular":
        raise HTTPException(403)
    async with provider(request.app.state.settings) as client:
        await client.admin.sign_out(token, scope="local")
    await db.execute(
        insert(RevokedSession)
        .values(session_id=user.session_id)
        .on_conflict_do_nothing()
    )
    await db.commit()
    return Response(status_code=204)


@router.post("/eval/token")
async def evaluation(payload: Evaluation, request: Request, db: DB) -> TokenResult:
    settings = request.app.state.settings
    if not settings.eval_enabled:
        raise HTTPException(404)
    # Bounded per-worker rolling window, independent of forwarded IP headers.
    window = request.app.state.issuances
    now = time.monotonic()
    while window and window[0] <= now - 60:
        window.popleft()
    if len(window) >= settings.eval_requests_per_minute:
        raise HTTPException(429, headers={"Retry-After": "60"})
    window.append(now)
    token = "ev_" + secrets.token_urlsafe(32)
    async with db.begin():
        user = User(
            user_type="evaluation",
            eval_digest=digest(token),
            eval_expires_at=func.clock_timestamp()
            + timedelta(seconds=settings.eval_ttl_seconds),
        )
        user.profile = Profile(
            city=payload.city,
            diet=payload.diet,
            allergens=payload.allergens,
            default_budget_paise=to_paise(payload.budget),
        )
        db.add(user)
    return TokenResult(token=token)
