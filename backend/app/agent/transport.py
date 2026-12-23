import asyncio
import hashlib
import json
import re
from contextlib import AsyncExitStack
from time import perf_counter

import httpx
from jsonschema import Draft202012Validator
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

MUTATIONS = {
    "add_to_cart",
    "update_cart_item",
    "replace_cart_item",
    "remove_from_cart",
    "clear_cart",
    "place_order",
}
SENSITIVE = {"place_order", "confirm_high_value_order", "preview_order"}


class ToolFailure(Exception):
    def __init__(self, code, details=None):
        self.code = code
        self.details = details or {}
        super().__init__(code)


def public(value):
    if isinstance(value, list):
        return [public(v) for v in value]
    if isinstance(value, dict):
        return {
            k: public(v)
            for k, v in value.items()
            if k
            not in {
                "confirmation_id",
                "delivery_destination",
                "cancellation_reason",
                "description",
                "user_id",
                "token",
            }
        }
    if isinstance(value, str):
        from app.agent.provider import sanitize

        return sanitize(value)
    return value


class Tools:
    def __init__(self, settings, bearer, key, answer):
        self.settings = settings
        self.bearer = bearer
        self.key = key
        self.answer = answer
        self.stack = AsyncExitStack()
        self.session = None
        self.seen = set()
        self.definitions = {}

    async def connect(self):
        url = httpx.URL(
            self.settings.mcp_server_url.get_secret_value()
            if self.settings.mcp_server_url
            else "http://localhost:8000/mcp"
        )
        if (
            url.path != "/mcp"
            or url.userinfo
            or url.query
            or url.fragment
            or not (
                url.scheme == "https"
                or url.scheme == "http"
                and url.host in {"127.0.0.1", "localhost", "::1"}
            )
        ):
            raise ToolFailure("MCP_CONFIGURATION")
        enter = self.stack.enter_async_context
        http = await enter(
            httpx.AsyncClient(
                headers={"Authorization": "Bearer " + self.bearer},
                trust_env=False,
                follow_redirects=False,
                timeout=self.settings.agent_tool_timeout,
            )
        )
        reader, writer, _ = await enter(
            streamable_http_client(str(url), http_client=http)
        )
        self.session = await enter(ClientSession(reader, writer))
        await self.session.initialize()
        self.definitions = {t.name: t for t in (await self.session.list_tools()).tools}

    async def call(self, name, **args):
        if name in SENSITIVE:
            raise ToolFailure("ACTION_BLOCKED")
        return await self._execute(name, args)

    async def checkout(self, name, **args):
        if name not in SENSITIVE:
            raise ToolFailure("ACTION_BLOCKED")
        return await self._execute(name, args)

    async def _execute(self, name, args):
        args = {k: v for k, v in args.items() if v is not None}
        signature = (
            name,
            hashlib.sha256(json.dumps(args, sort_keys=True).encode()).digest(),
        )
        if signature in self.seen or len(self.seen) >= self.settings.agent_tool_limit:
            raise ToolFailure("TOOL_LIMIT")
        self.seen.add(signature)
        if name in MUTATIONS:
            args["idempotency_key"] = hashlib.sha256(
                f"{self.key}:{name}".encode()
            ).hexdigest()
        start = perf_counter()
        trace = {
            "tool": name,
            "arguments": sorted(set(args) - {"idempotency_key", "confirmation_id"}),
            "success": False,
            "result": "MCP_FAILURE",
        }
        self.answer.tool_trace.append(trace)
        from app.api.events import emit

        emit("tool_started", {"tool": name, "arguments": trace["arguments"]})
        self.answer.usage.tool_calls += 1
        try:
            async with asyncio.timeout(self.settings.agent_tool_timeout):
                if self.session is None:
                    await self.connect()
                tool = self.definitions[name]
                Draft202012Validator(tool.inputSchema).validate(args)
                result = await self.session.call_tool(name, args)
                data = result.structuredContent
                if not isinstance(data, dict):
                    raise ToolFailure("INVALID_RESULT")
                if result.isError:
                    error = data.get("error", {})
                    code = error.get("code", "MCP_FAILURE")
                    raise ToolFailure(
                        code if re.fullmatch("[A-Z_]{2,48}", code) else "MCP_FAILURE",
                        error.get("details"),
                    )
                Draft202012Validator(tool.outputSchema).validate(data)
                trace.update(
                    success=True,
                    result=f"{len(data['items'])} items"
                    if "items" in data
                    else "verified",
                )
                return data
        except ToolFailure as exc:
            trace["result"] = exc.code
            raise
        except Exception as exc:
            raise ToolFailure("MCP_FAILURE") from exc
        finally:
            trace["duration_ms"] = round((perf_counter() - start) * 1000, 2)
            emit("tool_completed" if trace["success"] else "tool_failed", trace)
