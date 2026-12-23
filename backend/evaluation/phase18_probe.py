import asyncio, json
from contextlib import AsyncExitStack
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

BASE = "https://backend-production-97372039.up.railway.app"


async def main():
    async with httpx.AsyncClient(base_url=BASE, timeout=25, trust_env=False) as http:
        token = (
            (
                await http.post(
                    "/api/eval/token",
                    json={
                        "city": "Bengaluru",
                        "diet": "veg",
                        "allergens": ["peanuts", "soy"],
                        "budget": 15000,
                    },
                )
            )
            .raise_for_status()
            .json()["token"]
        )
        headers = {"Authorization": f"Bearer {token}"}
        async with AsyncExitStack() as stack:
            client = await stack.enter_async_context(
                httpx.AsyncClient(headers=headers, timeout=25, trust_env=False)
            )
            reader, writer, _ = await stack.enter_async_context(
                streamable_http_client(BASE + "/mcp", http_client=client)
            )
            session = await stack.enter_async_context(ClientSession(reader, writer))
            await session.initialize()
            tools = await session.list_tools()
            assert len(tools.tools) == 14
            result = await session.call_tool(
                "search_restaurants", {"query": "dosa", "city": "Bengaluru", "limit": 5}
            )
            assert not result.isError, result.structuredContent
            print(
                "SCENARIO 1 PASS: SDK context-managed transport initializes 14 typed tools and live search succeeds"
            )
    print("CLIENT CLEANUP PASS")


asyncio.run(main())
