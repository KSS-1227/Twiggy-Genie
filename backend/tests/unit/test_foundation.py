from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.db.session import get_session


def test_settings():
    settings = Settings(
        _env_file=None, database_url="sensitive", gemini_api_key="sensitive"
    )
    assert "sensitive" not in repr(settings) + settings.model_dump_json()
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="production")
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            app_env="production",
            debug=True,
            database_url="sensitive",
            frontend_url="https://example.org",
        )


async def test_rollback(monkeypatch):
    session = AsyncMock()
    factory = MagicMock()
    manager = factory.return_value
    manager.__aenter__.return_value = session
    monkeypatch.setattr("app.db.session.AsyncSession", factory)
    dependency = get_session(MagicMock())
    assert await anext(dependency) is session
    with pytest.raises(ValueError):
        await dependency.athrow(ValueError())
    session.rollback.assert_awaited_once()
    manager.__aexit__.assert_awaited_once()
