import logging

from fastapi.security import HTTPBearer
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.exceptions import HTTPException
from starlette.requests import Request

from app.mcp_server.tools import build_server
from app.services.identity import authenticate, bearer


def manager(settings):
    # The SDK's diagnostic records can contain complete messages and header values.
    for module in ("mcp.server", "mcp.shared"):
        logging.getLogger(module).setLevel(logging.CRITICAL)
    return StreamableHTTPSessionManager(
        app=build_server(),
        stateless=True,
        json_response=True,
        max_request_body_size=65536,
        security_settings=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=settings.mcp_allowed_hosts,
            allowed_origins=settings.origins,
        ),
    )


class Endpoint:
    async def __call__(self, scope, receive, send):
        request = Request(scope, receive)
        state = request.app.state
        settings = state.settings
        origins = request.headers.getlist("origin")
        if origins and (len(origins) != 1 or origins[0] not in settings.origins):
            raise HTTPException(403)
        if (
            request.headers.getlist("host") != [request.headers.get("host")]
            or request.headers.get("host") not in settings.mcp_allowed_hosts
        ):
            raise HTTPException(421)
        token = await bearer(request, await HTTPBearer(auto_error=False)(request))
        if state.engine is None:
            raise HTTPException(503)
        async with AsyncSession(state.engine, expire_on_commit=False) as db, db.begin():
            request.state.principal = await authenticate(db, settings, token)
        await state.mcp.handle_request(scope, receive, send)
