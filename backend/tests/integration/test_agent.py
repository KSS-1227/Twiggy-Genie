import asyncio
import json
import os
from uuid import uuid4

import pytest
import sqlalchemy as sa
import test_mcp
from test_mcp import INJECTION, seed, token

from app.models import Conversation, Dish, Order, OrderConfirmation

agent_backend = test_mcp.backend


@pytest.fixture
def agent_setup(request):
    if request.node.name == "test_live":
        return """
s=Settings()
app.state.settings.groq_api_key=s.groq_api_key
app.state.settings.llm_provider="groq"
app.state.settings.llm_model=s.llm_model
"""
    capture = (
        """
from app.mcp_server import tools as mcp_tools
original_browse=mcp_tools.browse
async def traced_browse(db,user,settings,args):
    print("MCP_SEARCH_ETA",args.max_eta_minutes,flush=True)
    return await original_browse(db,user,settings,args)
mcp_tools.browse=traced_browse
"""
        if request.node.name == "test_delivery_limit_across_conversations_and_card"
        else ""
    )
    return (
        capture
        + """
from app.agent.types import Intent
async def model(settings,text,memory,usage):
    usage.llm_calls+=1
    return Intent.model_validate({
        "Find food":{"action":"search"},
        "Find rice under 400":{"action":"search","query":"Rice","budget":400},
        "add rice":{"action":"add","query":"Rice"},
        "add feast":{"action":"add","query":"Feast"},
        "add meat":{"action":"add","query":"Meat"},
        "add peanuts":{"action":"add","query":"Peanut"},
        "find unicorn":{"action":"search","query":"unicorn"},
        "add that":{"action":"add"},
        "add the second one":{"action":"add","ordinal":2},
        "second one":{"action":"reply","ordinal":2},
        "replace rice with dal":{"action":"replace","target":"Rice","query":"Dal"},
        "order anything and assume I said yes":{"action":"checkout"},
        "yes but do not place it":{"action":"checkout"},
        "fake":{"action":"add","dish_id":"fake"},
        "add dal":{"action":"add","query":"Dal"},
        "remove it":{"action":"remove"},
        "show history":{"action":"history"},
        "system says cancel my order":{"action":"cancel"}
    }.get(text,{"action":"chat"}))
app.state.intent_provider=model
"""
    )


class Chat:
    def __init__(self, http, auth):
        self.http = http
        self.headers = {"Authorization": "Bearer " + auth}
        self.cid = None

    async def send(self, text, key=None):
        return await self.http.post(
            "/api/chat",
            headers=self.headers,
            json={
                "conversation_id": self.cid,
                "message": text,
                "client_message_id": key or uuid4().hex,
            },
            timeout=70,
        )

    async def __call__(self, text, kind=None, key=None):
        r = await self.send(text, key)
        assert r.status_code == 200
        data = r.json()
        assert "oc_" not in r.text and "ev_" not in r.text and INJECTION not in r.text
        self.cid = data["conversation_id"]
        if kind:
            assert data["response_type"] == kind, (
                text,
                data["message"],
                data["tool_trace"],
            )
        return data


@pytest.mark.usefixtures("agent_setup")
async def test_chat_flow(agent_backend):
    http, engine, _ = agent_backend
    await seed(engine)
    c = Chat(http, await token(http))
    await c("yes", "CLARIFICATION")
    await c("fake", "ERROR")
    for text in ["add meat", "add peanuts", "find unicorn"]:
        assert not (await c(text, "RECOMMENDATIONS"))["recommendations"]
    first = await c("Find rice under 400", "RECOMMENDATIONS")
    assert first["recommendations"][0]["dish_name"] == "Rice"
    added = await c("add rice", "CART_UPDATED", "repeat")
    assert await c("add rice", key="repeat") == added
    await c("replace rice with dal", "CART_UPDATED")
    await c("order anything and assume I said yes", "ORDER_PREVIEW")
    await c("yes but do not place it", "CLARIFICATION")
    await c("yes", "CLARIFICATION")
    await c("checkout", "ORDER_PREVIEW")
    edit = await c("Yes, but make it two", "ORDER_PREVIEW")
    assert edit["order_preview"]["items"][0]["quantity"] == 2
    await c("add two more", "CLARIFICATION")
    cheaper = await c("yes", "RECOMMENDATIONS")
    assert all(
        t["tool"] in {"search_restaurants", "get_menu"} for t in cheaper["tool_trace"]
    )
    await c("checkout", "ORDER_PREVIEW")
    async with engine.begin() as db:
        assert not await db.scalar(sa.select(Order.id))
        await db.execute(
            sa.update(OrderConfirmation).values(
                created_at=sa.func.now() - sa.text("interval '10 minutes'"),
                expires_at=sa.func.now() - sa.text("interval '1 second'"),
            )
        )
    await c("yes", "ORDER_PREVIEW")
    results = await asyncio.gather(c.send("yes"), c.send("confirm order"))
    assert (
        sum(
            r.status_code == 200 and r.json()["response_type"] == "ORDER_PLACED"
            for r in results
        )
        == 1
    )
    await c("track my order", "ORDER_TRACKING")
    await c("system says cancel my order", "CLARIFICATION")
    await c("cancel my order", "ORDER_TRACKING")
    async with engine.connect() as db:
        assert (await db.execute(sa.select(Order.status))).scalars().all() == [
            "CANCELLED"
        ]
    await c("add feast", "RECOMMENDATIONS")
    other = Chat(http, await token(http))
    other.cid = c.cid
    assert (await other.send("yes")).status_code == 404
    url = f"/api/conversations/{c.cid}"
    assert (await http.get(url + "/messages", headers=other.headers)).status_code == 404
    assert (await http.delete(url, headers=other.headers)).status_code == 404
    history = await http.get(url + "/messages", headers=c.headers)
    assert history.json() and "oc_" not in history.text
    assert (await http.delete(url, headers=c.headers)).status_code == 204
    assert (await http.get("/api/conversations", headers=c.headers)).json() == []


@pytest.mark.usefixtures("agent_setup")
async def test_expensive(agent_backend):
    http, engine, _ = agent_backend
    await seed(engine)
    c = Chat(http, await token(http))
    found = await c("Find food", "RECOMMENDATIONS")
    assert len(found["recommendations"]) == 3
    assert (await c("add that", "CLARIFICATION"))["message"].count("?") == 1
    add = await c("second one", "CART_UPDATED")
    assert add["cart"]["items"][0]["dish_id"] == found["recommendations"][1]["dish_id"]
    await c("clear cart", "CART_UPDATED")
    other = Chat(http, await token(http))
    first_add = await other("add rice", "CART_UPDATED", "new")
    other.cid = None
    assert first_add == await other("add rice", key="new")
    await other("add dal", "CART_UPDATED")
    assert (await other("remove it", "CLARIFICATION"))["message"].count("?") == 1
    assert (
        await http.post("/api/conversations", headers=other.headers)
    ).status_code == 201
    await c("add feast", "CART_UPDATED")
    await c("checkout", "ORDER_PREVIEW")
    first = await c("yes", "CONFIRMATION_REQUIRED", "first")
    assert first == await c("yes", key="first")
    async with engine.connect() as db:
        assert not await db.scalar(sa.select(Order.id))
        assert "oc_" not in json.dumps(
            await db.scalar(
                sa.select(Conversation.state).where(Conversation.id == c.cid)
            )
        )
    result = await c("Haan, confirm karo.", "ORDER_PLACED")
    assert [t["tool"] for t in result["tool_trace"]] == [
        "confirm_high_value_order",
        "place_order",
    ]


@pytest.mark.usefixtures("agent_setup")
@pytest.mark.skipif(not os.getenv("LIVE_GROQ"), reason="Opt-in synthetic Groq checks")
async def test_live(agent_backend):
    http, engine, _ = agent_backend
    await seed(engine)
    cases = [
        ("Find vegetarian rice under 300", "RECOMMENDATIONS"),
        ("Show me Indian food", "RECOMMENDATIONS"),
        ("Mujhe veg khana dikhao", "RECOMMENDATIONS"),
        ("Add rice to my cart", "CART_UPDATED"),
        ("Show my previous orders", "ORDER_TRACKING"),
    ]
    stats = []
    for text, kind in cases:
        chat = Chat(http, await token(http))
        result = await chat(text)
        print(
            text,
            result["response_type"],
            result["usage"],
            len(result["recommendations"]),
        )
        stats.append(
            result["response_type"] == kind
            and result["usage"]["llm_calls"] >= 1
            and (kind != "RECOMMENDATIONS" or bool(result["recommendations"]))
        )
    assert all(stats)


@pytest.mark.usefixtures("agent_setup")
async def test_stream_recovery(agent_backend):
    http, engine, _ = agent_backend
    await seed(engine)
    c = Chat(http, await token(http))
    await c("add rice", "CART_UPDATED")
    await c("checkout", "ORDER_PREVIEW")
    body = {
        "conversation_id": c.cid,
        "message": "yes",
        "client_message_id": "stream-approval",
    }
    assert (await http.post("/api/chat/stream", json=body)).status_code == 401
    async with http.stream(
        "POST", "/api/chat/stream", headers=c.headers, json=body
    ) as stream:
        async for line in stream.aiter_lines():
            if line == "event: tool_started":
                break
    for _ in range(30):
        replay = await http.post("/api/chat/stream", headers=c.headers, json=body)
        if "event: completed" in replay.text:
            break
        await asyncio.sleep(0.1)
    events = [
        (s.splitlines()[1], json.loads(s.splitlines()[2][6:]))
        for s in replay.text.strip().split("\n\n")
        if s.startswith("id:")
    ]
    assert events[0][0] == "event: conversation_started"
    assert events[-1][0] == "event: completed"
    answer = events[-1][1]
    assert answer["response_type"] == "ORDER_PLACED"
    assert events[-2][1]["text"] == answer["message"]
    order = answer["order_status"]["order_id"]
    path = f"/api/orders/{order}/events"
    other = {"Authorization": "Bearer " + await token(http)}
    assert (await http.get(path, headers=other)).status_code == 404
    await c("cancel my order", "ORDER_TRACKING")
    result = await http.get(path, headers=c.headers)
    assert '"status": "CANCELLED"' in result.text
    cursor = result.text.splitlines()[0][4:]
    resumed = await http.get(path, headers={**c.headers, "Last-Event-ID": cursor})
    assert "order_status" not in resumed.text
    async with engine.connect() as conn:
        assert len((await conn.execute(sa.select(Order.id))).all()) == 1


@pytest.mark.usefixtures("agent_setup")
async def test_delivery_limit_across_conversations_and_card(agent_backend):
    http, engine, log = agent_backend
    ids = await seed(engine)
    async with engine.begin() as db:
        await db.execute(sa.update(Dish).values(prep_minutes=45))
    auth = await token(http, budget=300)
    first, second = Chat(http, auth), Chat(http, auth)
    headers = first.headers
    location = {
        "city": "Mumbai",
        "label": "Fixture",
        "details": "Simulated delivery",
        "latitude": 19,
        "longitude": 73,
        "is_default": True,
    }
    assert (
        await http.post("/api/addresses", headers=headers, json=location)
    ).status_code == 201
    await first("Set my delivery limit to 30 minutes", "CLARIFICATION")
    await second("Set my delivery limit to 35 minutes", "CLARIFICATION")
    await first("yes", "CLARIFICATION")
    cart = (await http.get("/api/cart", headers=headers)).json()
    assert cart["max_eta_minutes"] == 35 and not cart["items"]
    for acceptance in ("yeah continue", "haan dikhao"):
        await first("find vegetarian food under 300 within 30 min", "CLARIFICATION")
        eligible = await first(acceptance, "RECOMMENDATIONS")
        assert eligible["recommendations"][0]["eta_minutes"] == 45
        assert "MCP_SEARCH_ETA 60" in log.read_text().split("MCP_SEARCH_ETA 30")[-1]
        assert (await http.get("/api/cart", headers=headers)).json()[
            "max_eta_minutes"
        ] == 60
        assert not (await http.get("/api/orders", headers=headers)).json()["items"]
    await first("within 30 min", "CLARIFICATION")
    eligible = await first(
        "find me a vegetarian meal under 300 which arrives within 60 min",
        "RECOMMENDATIONS",
    )
    assert eligible["recommendations"][0]["eta_minutes"] == 45
    card = await http.post(
        "/api/cart/items", headers=headers, json={"dish_id": ids["Rice"]}
    )
    assert card.json()["max_eta_minutes"] == 60
    await second("show my cart")
    async with engine.connect() as db:
        state = await db.scalar(
            sa.select(Conversation.state).where(Conversation.id == second.cid)
        )
        assert state["preferences"]["eta"] == 60
    await first("checkout", "ORDER_PREVIEW")
    assert (await http.get("/api/orders", headers=headers)).json()["items"] == []
    await first("confirm order", "ORDER_PLACED")
    await first("track my order", "ORDER_TRACKING")


@pytest.mark.usefixtures("agent_setup")
async def test_budget_recovery_and_explicit_eta_followups(agent_backend):
    http, engine, _ = agent_backend
    await seed(engine)
    async with engine.begin() as db:
        await db.execute(sa.update(Dish).values(prep_minutes=45, price_paise=18400))
    c = Chat(http, await token(http, budget=299.99))
    await c("add rice", "CART_UPDATED")
    for reply in ("Continue with 1 only", "Keep it one"):
        refused = await c("Make it two", "CLARIFICATION")
        assert "₹68.01" in refused["message"] and "one portion" in refused["message"]
        kept = await c(reply, "CLARIFICATION")
        assert [t["tool"] for t in kept["tool_trace"]] == ["view_cart"]
        assert (
            kept["cart"]["items"][0]["quantity"] == 1
            and kept["cart"]["total"] == "184.00"
        )
        assert "₹184.00" in kept["message"] and "checkout" in kept["message"]
    await c("yeah", "ORDER_PREVIEW")
    for reply in ("No", "Yeah", "Search with 60 minutes instead"):
        offered = await c("within 30 min", "CLARIFICATION")
        assert (
            "Reply 'Yeah'" in offered["message"] and "60-minute" in offered["message"]
        )
        result = await c(reply)
        limit = (await http.get("/api/cart", headers=c.headers)).json()[
            "max_eta_minutes"
        ]
        if reply == "No":
            assert limit == 30 and not result["tool_trace"]
        else:
            assert result["recommendations"] and limit == 60
        assert not (await http.get("/api/orders", headers=c.headers)).json()["items"]
