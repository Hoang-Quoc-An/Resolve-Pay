from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_AUTH_SECRET = "p240-demo-auth-session"
DEFAULT_STAFF_PASSCODE = "resolvepay-demo"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # App
    app_name: str = "AI20K Agent"
    app_env: Literal["development", "production", "test"] = "development"
    app_port: int = Field(default=8000, ge=1, le=65535)
    app_host: str = "0.0.0.0"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    cors_origins: str = "http://localhost:3000"
    enable_debug_investigate: bool = False
    # Demo-only fault scenarios.  Both the API and UI must honour this flag.
    enable_fault_injection: bool = False

    # Auth
    auth_secret_key: str = DEFAULT_AUTH_SECRET
    staff_portal_passcode: str = DEFAULT_STAFF_PASSCODE

    # LLM
    openai_api_key: str = ""
    openai_model: str = "gpt-5.6-terra"
    mistral_api_key: str = ""
    gemini_api_key: str = ""
    mistral_model: str = "mistral-small-2603"
    gemini_model: str = "gemini-2.5-flash"
    llm_temperature: float = Field(default=0.7, ge=0.0, le=2.0)

    # Database
    database_url: str = "sqlite:///./data/app.db"
    database_seed_on_startup: bool = False

    # Sổ cái — nhịp job đối soát. `None` = theo môi trường: 5 phút ở production,
    # 30 giây ở dev, cùng nhịp với bộ quét SLA đã có.
    ledger_reconcile_interval_seconds: int | None = None

    @property
    def ledger_reconcile_interval(self) -> int:
        if self.ledger_reconcile_interval_seconds is not None:
            return self.ledger_reconcile_interval_seconds
        return 300 if self.app_env == "production" else 30

    # Vector Store
    chroma_persist_dir: str = "./data/chroma"

    @model_validator(mode="after")
    def _reject_demo_secrets_in_production(self) -> "Settings":
        """Không cho phép chạy production với secret mặc định của bản demo."""
        if self.app_env != "production":
            return self
        insecure = [
            name
            for name, value, default in (
                ("AUTH_SECRET_KEY", self.auth_secret_key, DEFAULT_AUTH_SECRET),
                ("STAFF_PORTAL_PASSCODE", self.staff_portal_passcode, DEFAULT_STAFF_PASSCODE),
            )
            if value == default
        ]
        if insecure:
            raise ValueError(
                "APP_ENV=production yêu cầu đặt giá trị riêng cho: " + ", ".join(insecure),
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
