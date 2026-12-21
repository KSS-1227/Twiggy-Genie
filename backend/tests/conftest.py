import pytest

from app.core.config import Settings


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for key in Settings.model_fields:
        monkeypatch.delenv(key.upper(), raising=False)
