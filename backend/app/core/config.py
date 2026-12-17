from typing import Annotated, Any, Literal, cast

from pydantic import (
    AnyUrl,
    BeforeValidator,
    PostgresDsn,
    SecretStr,
    computed_field,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing_extensions import Self


def parse_cors(v: Any) -> list[str] | str:
    if isinstance(v, str) and not v.startswith("["):
        return [i.strip() for i in v.split(",") if i.strip()]
    elif isinstance(v, str):
        return v
    elif isinstance(v, list):
        return cast(list[str], v)
    raise ValueError(v)


LOCAL_SECRET_KEY = "changethis-local-only-secret-key-0123456789"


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
    # Where the browser reaches the app (the frontend, which proxies /api).
    # Google redirects to FRONTEND_HOST/api/oauth/google/callback.
    FRONTEND_HOST: str = "http://localhost:3000"

    # Signs session JWTs and the OAuth state cookie. The default is for
    # ENVIRONMENT=local only; elsewhere set a random value of 32+ bytes.
    SECRET_KEY: SecretStr = SecretStr(LOCAL_SECRET_KEY)
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 8
    # Google OAuth client (console.cloud.google.com > Credentials); sign-in
    # answers 503 while unset.
    GOOGLE_CLIENT_ID: str | None = None
    GOOGLE_CLIENT_SECRET: SecretStr | None = None
    # OpenID discovery document; the e2e stack points it at a mock server.
    GOOGLE_DISCOVERY_URL: str = (
        "https://accounts.google.com/.well-known/openid-configuration"
    )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def COOKIE_SECURE(self) -> bool:
        """Secure cookies everywhere but local (the dev server is plain http)."""
        return self.ENVIRONMENT != "local"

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

    # init_chat_model id, "provider:model"; "echo" = fake model for e2e tests
    # (app/agent/echo_model.py)
    LLM_MODEL: str = "anthropic:claude-sonnet-5-5"
    # Optional gateway (OpenAI- or Anthropic-compatible); unset = provider default
    # endpoint and the provider's own key env var (e.g. ANTHROPIC_API_KEY).
    LLM_BASE_URL: str | None = None
    LLM_API_KEY: SecretStr | None = None
    # Extra init_chat_model kwargs, JSON in the env, e.g.
    # {"use_responses_api": true, "store": false}
    LLM_MODEL_KWARGS: dict[str, Any] = {}

    REDIS_URL: str = "redis://localhost:6379/0"
    # A worker renews run:{id}:alive while generating; if the key expires,
    # the run is treated as crashed.
    RUN_HEARTBEAT_TTL_SECONDS: int = 30
    # How long a finished run's event stream stays in Redis for late joiners.
    RUN_STREAM_TTL_SECONDS: int = 600
    # Upper bound on a run's Redis keys while it runs, in case the worker dies
    # before setting RUN_STREAM_TTL_SECONDS.
    RUN_SAFETY_TTL_SECONDS: int = 86400
    # On shutdown, how long running replies get to finish before they are
    # interrupted. Keep it under the container's stop timeout (ECS: at most
    # 120 s), so they end cleanly before SIGKILL.
    RUN_SHUTDOWN_TIMEOUT_SECONDS: float = 110

    @model_validator(mode="after")
    def _enforce_secret_key(self) -> Self:
        key = self.SECRET_KEY.get_secret_value()
        if self.ENVIRONMENT != "local" and (key == LOCAL_SECRET_KEY or len(key) < 32):
            raise ValueError("Set SECRET_KEY (32+ bytes) outside ENVIRONMENT=local")
        return self


settings = Settings()
