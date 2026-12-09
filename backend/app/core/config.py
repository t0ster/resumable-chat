from typing import Annotated, Any, Literal, cast

from pydantic import AnyUrl, BeforeValidator, PostgresDsn, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


def parse_cors(v: Any) -> list[str] | str:
    if isinstance(v, str) and not v.startswith("["):
        return [i.strip() for i in v.split(",") if i.strip()]
    elif isinstance(v, str):
        return v
    elif isinstance(v, list):
        return cast(list[str], v)
    raise ValueError(v)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Use top level .env file (one level above ./backend/)
        env_file="../.env",
        env_ignore_empty=True,
        extra="ignore",
    )
    API_V1_STR: str = "/api/v1"
    PROJECT_NAME: str = "Resumable Chat"
    ENVIRONMENT: Literal["local", "staging", "production"] = "local"
    FRONTEND_HOST: str = "http://localhost:5173"

    BACKEND_CORS_ORIGINS: Annotated[
        list[AnyUrl] | str, BeforeValidator(parse_cors)
    ] = []

    @computed_field  # type: ignore[prop-decorator]
    @property
    def all_cors_origins(self) -> list[str]:
        return [str(origin).rstrip("/") for origin in self.BACKEND_CORS_ORIGINS] + [
            self.FRONTEND_HOST
        ]

    POSTGRES_SERVER: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str = "postgres"
    POSTGRES_PASSWORD: str = "changethis"
    POSTGRES_DB: str = "app"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def SQLALCHEMY_DATABASE_URI(self) -> PostgresDsn:
        return PostgresDsn.build(
            scheme="postgresql+psycopg",
            username=self.POSTGRES_USER,
            password=self.POSTGRES_PASSWORD,
            host=self.POSTGRES_SERVER,
            port=self.POSTGRES_PORT,
            path=self.POSTGRES_DB,
        )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def PSYCOPG_URI(self) -> str:
        """Plain libpq URI for psycopg (the LangGraph checkpointer)."""
        return str(self.SQLALCHEMY_DATABASE_URI).replace(
            "postgresql+psycopg://", "postgresql://", 1
        )

    # init_chat_model id, "provider:model"
    LLM_MODEL: str = "anthropic:claude-sonnet-5-5"

    REDIS_URL: str = "redis://localhost:6379/0"
    # A worker renews run:{id}:alive while generating; if the key expires,
    # the run is treated as crashed.
    RUN_HEARTBEAT_TTL_SECONDS: int = 30
    # How long a finished run's event stream stays in Redis for late joiners.
    RUN_STREAM_TTL_SECONDS: int = 600


settings = Settings()
