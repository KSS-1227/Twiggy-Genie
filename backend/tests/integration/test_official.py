from pathlib import Path

import pytest
import test_mcp
from sqlalchemy.ext.asyncio import AsyncSession

from app.ingestion.files import intents, load
from app.ingestion.store import ingest, verify

official_backend = test_mcp.backend
DATA = Path(__file__).resolve().parents[3] / "twiggy_genie_v1"


@pytest.fixture
def agent_setup():
    return """
from datetime import datetime,timezone
from app.mcp_server import tools
tools.clock=lambda:datetime(2026,12,22,8,tzinfo=timezone.utc)
from app.agent.types import Intent
async def classify(*args):
    return Intent(action="search",query="Mysore Masala Dosa")
app.state.intent_provider=classify
"""


@pytest.mark.usefixtures("agent_setup")
async def test_official_journey(official_backend):
    http, engine, _ = official_backend
    data = load(DATA, "json")
    assert data == load(DATA, "csv")
    assert len(intents(DATA / "intents.json")) == 40
    async with AsyncSession(engine) as session:
        await ingest(session, data)
        assert (await ingest(session, data))["unchanged"] == 3120
        assert (await verify(session))["orphans"] == 0
    profile = {"city": "Bengaluru", "diet": "veg", "allergens": [], "budget": 1000}
    auth = (await http.post("/api/eval/token", json=profile)).json()["token"]
    headers = {"Authorization": "Bearer " + auth}
    answer = await http.post(
        "/api/chat",
        headers=headers,
        json={
            "message": "Find Mysore Masala Dosa",
            "client_message_id": "official-search",
        },
    )
    choices = answer.json()["recommendations"]
    source_names = {d.name for d in data.dishes if "Mysore Masala Dosa" in d.name}
    assert choices and all(d["dish_name"] in source_names for d in choices)
    catalogue = await http.get(
        "/api/restaurants",
        headers=headers,
        params={"available": "true", "q": "Chaat Hub 1"},
    )
    assert catalogue.status_code == 200
    async with test_mcp.client(auth, engine, []) as call:
        matches = await call(
            "search_restaurants", query="Chaat Hub 1", city="Bengaluru"
        )
        assert matches["items"]
        menu = await call("get_menu", restaurant_id="R001", query="Mysore Masala Dosa")
        assert menu["items"] and "description" not in menu["items"][0]
        assert "D0001" in {d["dish_external_id"] for d in menu["items"]}
        cart = await call("add_to_cart", dish_id="D0001")
        assert cart["items"][0]["unit_price"] == "343.00"
        await call("view_cart")
        preview = await call("preview_order")
        order = await call("place_order", confirmation_id=preview["confirmation_id"])
        assert (await call("track_order", order_id=order["order_id"]))[
            "status"
        ] == "PLACED"
        await call("cancel_order", order_id=order["order_id"])
