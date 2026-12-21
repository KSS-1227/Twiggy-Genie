import asyncio

from fastapi import APIRouter, Request, Response
from sqlalchemy import text

router = APIRouter(tags=["Operations"])


@router.get("/api/health")
@router.get("/health")
async def health(request: Request) -> dict[str, str]:
    settings = request.app.state.settings
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
    }


@router.get(
    "/api/ready",
    responses={503: {"description": "Database unavailable or unconfigured"}},
)
async def ready(request: Request, response: Response) -> dict[str, str]:
    engine = request.app.state.engine
    database = "unconfigured"
    if engine is not None:
        try:
            async with asyncio.timeout(3), engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
            return {"status": "ready", "database": "ok"}
        except Exception:  # noqa: BLE001 - normalize driver and network failures
            database = "unavailable"
    response.status_code = 503
    return {"status": "not_ready", "database": database}
