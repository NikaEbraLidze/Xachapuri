from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from contracts.payment_profiles import enabled_routes


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    mandate_backend: Literal["bank_managed", "solana_devnet"] = "bank_managed"
    payment_provider: Literal["flitt", "stripe", "solana_devnet"] = "flitt"
    payment_enabled_providers: str | None = None

    @property
    def enabled_payment_routes(self) -> tuple[str, ...]:
        return enabled_routes(self.payment_provider, self.payment_enabled_providers)

    gaia_authorization_secret: SecretStr | None = None
    gaia_database_path: str = ".data/gaia.sqlite3"
    payment_service_url: str = "http://127.0.0.1:8010"
    solana_adapter_url: str = "http://127.0.0.1:8005"
    authorization_ttl_seconds: int = Field(default=300, ge=10, le=900)
    # Injection screen: Gemini Decision 1. Without a key, /v1/screenings returns 503.
    gemini_api_key: SecretStr | None = None
    screen_model: str = "gemini-decision-1"
    screen_threshold: float = Field(default=0.5, gt=0, lt=1)
    screen_timeout_seconds: float = Field(default=10.0, gt=0, le=60)

    @model_validator(mode="after")
    def check_profile(self) -> "Settings":
        self.enabled_payment_routes
        supported_profiles = {
            ("bank_managed", "flitt"),
            ("bank_managed", "stripe"),
            ("solana_devnet", "solana_devnet"),
        }
        if (self.mandate_backend, self.payment_provider) not in supported_profiles:
            raise ValueError("Unsupported mandate and payment profile combination")
        if self.app_env == "production":
            raise ValueError("Production payments are outside this hackathon starter")
        secret = self.gaia_authorization_secret
        if secret is not None and secret.get_secret_value() and len(secret.get_secret_value()) < 32:
            raise ValueError("GAIA_AUTHORIZATION_SECRET must contain at least 32 characters")
        return self


settings = Settings()
