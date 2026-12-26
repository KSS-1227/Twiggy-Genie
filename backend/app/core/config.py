from typing import Annotated, Literal, Self

from pydantic import AnyHttpUrl, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_ignore_empty=True, hide_input_in_errors=True
    )
    app_name: str = "twiggy-genie"
    app_env: Literal["development", "test", "production"] = "development"
    app_version: str = "0.1.0"
    debug: bool = False
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    host: str = "127.0.0.1"
    port: int = Field(8000, ge=1, le=65535)
    delivery_speed_kmph: float = Field(24, ge=1, le=150)
    ignore_opening_hours: bool = False
    cart_quantity_limit: int = Field(20, ge=1, le=1000)
    confirmation_ttl_seconds: int = Field(300, ge=1, le=86400)
    order_transition_seconds: tuple[int, int, int, int] = (15, 35, 70, 120)
    order_poll_seconds: float = Field(2, gt=0, le=300)
    order_worker_enabled: bool = True
    city_references: dict[
        str,
        tuple[
            Annotated[float, Field(ge=-90, le=90)],
            Annotated[float, Field(ge=-180, le=180)],
        ],
    ] = Field(default_factory=dict)
    database_url: SecretStr | None = None
    migration_database_url: SecretStr | None = None
    frontend_url: AnyHttpUrl = AnyHttpUrl("http://localhost:3000")
    cors_origins: list[AnyHttpUrl] | None = None
    supabase_url: SecretStr | None = None
    supabase_publishable_key: SecretStr | None = None
    supabase_secret_key: SecretStr | None = None
    eval_token_secret: SecretStr | None = None
    eval_enabled: bool = False
    eval_ttl_seconds: int = Field(86400, ge=1, le=2592000)
    eval_requests_per_minute: int = Field(300, ge=1, le=10000)
    llm_provider: str | None = None
    llm_model: str | None = None
    llm_temperature: float = Field(0, ge=0, le=2)
    llm_timeout_seconds: float = Field(15, gt=0, le=60)
    llm_retries: int = Field(1, ge=0, le=3)
    llm_input_usd_per_million: float | None = Field(None, ge=0)
    llm_output_usd_per_million: float | None = Field(None, ge=0)
    agent_tool_limit: int = Field(8, ge=1, le=20)
    agent_iteration_limit: int = Field(24, ge=1, le=64)
    agent_tool_timeout: float = Field(12, gt=0, le=60)
    agent_capability_key: SecretStr | None = Field(None, min_length=32)
    gemini_api_key: SecretStr | None = None
    groq_api_key: SecretStr | None = None
    mcp_server_url: SecretStr | None = None
    mcp_allowed_hosts: list[str] = [
        "localhost",
        "127.0.0.1",
        "[::1]",
        "localhost:8000",
        "127.0.0.1:8000",
        "[::1]:8000",
    ]

    @property
    def origins(self) -> list[str]:
        urls = [self.frontend_url] if self.cors_origins is None else self.cors_origins
        return [str(url).rstrip("/") for url in urls]

    @model_validator(mode="after")
    def check_environment(self) -> Self:
        offsets = self.order_transition_seconds
        if not 0 < offsets[0] < offsets[1] < offsets[2] < offsets[3] <= 86400:
            raise ValueError("Order transition offsets must increase within a day")
        for url in [self.frontend_url, *(self.cors_origins or [])]:
            if (
                url.username
                or url.password
                or url.query
                or url.fragment
                or url.path != "/"
                or "*" in url.host
            ):
                raise ValueError("Expected a bare HTTP origin")
        if self.app_env == "production" and (
            self.debug
            or not self.database_url
            or any(not o.startswith("https://") for o in self.origins)
        ):
            raise ValueError(
                "Production requires a database, debug off and HTTPS origins"
            )
        return self
