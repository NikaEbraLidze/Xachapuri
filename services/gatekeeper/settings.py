from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    mandate_backend: Literal["bank_managed", "solana_devnet"] = "bank_managed"
    payment_provider: Literal["flitt", "stripe", "solana_devnet"] = "flitt"
    gaia_authorization_secret: SecretStr | None = None
    gaia_database_path: str = ".data/gaia.sqlite3"
    payment_service_url: str = "http://127.0.0.1:8010"
    authorization_ttl_seconds: int = Field(default=300, ge=10, le=900)
    # Folder holding model.int8.onnx, tokenizer.json and meta.json. Empty uses the
    # model shipped in services/gatekeeper/screen_model.
    screen_model_dir: str | None = None

    @model_validator(mode="after")
    def check_profile(self) -> "Settings":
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
