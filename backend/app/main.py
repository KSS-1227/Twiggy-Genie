import asyncio
import json
import logging
import re
from collections import deque
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from decimal import Decimal
from http import HTTPStatus
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.routing import Route

from app.agent.provider import understand
from app.api.routes import account, auth, cart, catalogue, chat, groups, orders
from app.api.routes.health import router
from app.core.config import Settings
from app.db.session import create_engine
from app.mcp_server.transport import Endpoint, manager
from app.services import lifecycle
from app.services.cart_rules import MESSAGES, CartError
from app.services.orders import OrderError

logger = logging.getLogger("twiggy")


def error(request, status, code, message, headers=None, details=None):
    payload = {"code": code, "message": message}
    if details:
        payload["details"] = jsonable_encoder(details, custom_encoder={Decimal: str})
    return JSONResponse(
        {
            "error": payload,
            "request_id": request.state.request_id,
        },
        status_code=status,
        headers=headers,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = app.state.settings
    logger.setLevel(settings.log_level)
    if not logger.handlers:
        logger.addHandler(logging.StreamHandler())
        logger.propagate = False
    engine = create_engine(settings.database_url) if settings.database_url else None
    app.state.engine = engine
    task = (
        asyncio.create_task(lifecycle.worker(engine, settings))
        if engine is not None and settings.order_worker_enabled
        else None
    )
    try:
        app.state.mcp = manager(settings)
        async with app.state.mcp.run():
            yield
    finally:
        if task:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        if engine is not None:
            await engine.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    api = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Twiggy Genie diagnostics, authentication and user accounts",
        lifespan=lifespan,
    )
    api.state.settings = settings
    api.state.stream_counts = {}
    api.state.stream_tasks = set()
    api.state.intent_provider = understand
    api.include_router(chat.router)
    api.state.issuances = deque()
    api.include_router(router)
    api.include_router(auth.router)
    api.include_router(account.router)
    api.include_router(catalogue.router)
    api.include_router(cart.router)
    api.include_router(orders.router)
    api.include_router(groups.router)
    api.router.routes.append(
        Route(
            "/mcp",
            Endpoint(),
            methods=["POST", "GET", "DELETE"],
            include_in_schema=False,
        )
    )

    @api.exception_handler(OrderError)
    async def order_error(request: Request, exc: OrderError):
        return error(request, exc.status, exc.code, str(exc))

    @api.exception_handler(CartError)
    async def cart_error(request: Request, exc: CartError):
        return error(
            request, exc.status, exc.code, MESSAGES[exc.code], details=exc.details
        )

    @api.exception_handler(groups.GroupError)
    async def group_error(request: Request, exc: groups.GroupError):
        return error(request, exc.status, "GROUP_REQUEST_FAILED", str(exc))

    @api.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        phrase = (
            HTTPStatus(exc.status_code).phrase
            if exc.status_code in HTTPStatus
            else "Request failed"
        )
        return error(request, exc.status_code, "HTTP_ERROR", phrase, exc.headers)

    @api.exception_handler(RequestValidationError)
    async def validation(request: Request, exc: RequestValidationError):
        if (
            request.url.path in {"/api/orders", "/api/orders/confirm-extra"}
            and request.method == "POST"
            and any(
                e["type"] == "missing"
                and e["loc"] in {("body",), ("body", "confirmation_id")}
                for e in exc.errors()
            )
        ):
            return await order_error(request, OrderError("CONFIRMATION_REQUIRED", 422))
        if request.url.path.startswith("/api/cart/") and any(
            e["loc"] == ("body", "quantity") for e in exc.errors()
        ):
            return error(
                request,
                422,
                "INVALID_QUANTITY",
                MESSAGES["INVALID_QUANTITY"],
                details={"max_quantity": settings.cart_quantity_limit},
            )
        return error(request, 422, "VALIDATION_ERROR", "Invalid request")

    @api.middleware("http")
    async def diagnostics(request: Request, call_next):
        request.state.received_at = datetime.now(UTC)
        incoming = request.headers.get("x-request-id", "")
        if request.url.path.startswith(("/mcp", "/api/chat", "/api/conversations")):
            incoming = ""
        rid = (
            incoming if re.fullmatch(r"[A-Za-z0-9._-]{1,64}", incoming) else uuid4().hex
        )
        request.state.request_id = rid
        try:
            response = await call_next(request)
        except Exception:
            if request.url.path == "/mcp" or request.url.path.startswith("/mcp/"):
                raise
            response = error(request, 500, "INTERNAL_ERROR", "Internal server error")
        response.headers["X-Request-ID"] = rid
        if request.url.path.startswith(
            (
                "/api/auth/",
                "/api/eval/",
                "/api/profile",
                "/api/addresses",
                "/api/restaurants",
                "/api/dishes",
                "/api/cart",
                "/api/groups",
                "/api/orders",
                "/api/chat",
                "/api/conversations",
                "/mcp",
            )
        ):
            response.headers["Cache-Control"] = "no-store"
        logger.log(
            logging.ERROR if response.status_code >= 500 else logging.INFO,
            json.dumps(
                {
                    "event": "request",
                    "request_id": rid,
                    "method": request.method,
                    "status": response.status_code,
                    "route": getattr(request.scope.get("route"), "path", None),
                }
            ),
        )
        return response

    api.add_middleware(
        CORSMiddleware,
        allow_origins=settings.origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=[
            "X-Request-ID",
            "Authorization",
            "Content-Type",
            "Idempotency-Key",
            "MCP-Protocol-Version",
            "MCP-Session-Id",
            "Last-Event-ID",
        ],
        expose_headers=["X-Request-ID"],
    )
    return api


app = create_app()

if __name__ == "__main__":
    import uvicorn

    config = app.state.settings
    uvicorn.run(app, host=config.host, port=config.port, access_log=False)

