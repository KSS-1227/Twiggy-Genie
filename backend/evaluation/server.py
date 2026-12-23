from datetime import datetime

import uvicorn

from app.db.session import postgres_url
from app.main import app
from app.services import cart_rules, catalogue, delivery


def dinner(available, hours, now):
    return delivery.is_open(
        available, hours, datetime(2026, 12, 23, 19, tzinfo=delivery.IST)
    )


if __name__ == "__main__":
    settings = app.state.settings
    target = postgres_url(settings.database_url)
    if (
        target.host != "127.0.0.1"
        or target.database != "official_eval"
        or settings.llm_provider != "groq"
        or settings.llm_model != "openai/gpt-oss-120b"
        or settings.mcp_server_url.get_secret_value() != "http://127.0.0.1:8013/mcp"
    ):
        raise RuntimeError(
            "Expected local official_eval, Groq and loopback MCP on port 8013"
        )
    catalogue.is_open = cart_rules.is_open = dinner
    uvicorn.run(app, host="127.0.0.1", port=8013, access_log=False)
