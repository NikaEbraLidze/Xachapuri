from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    mandate_backend: Literal["bank_managed", "solana_devnet"] = "bank_managed"
    payment_provider: Literal["flitt", "stripe", "solana_devnet"] = "flitt"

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
        return self


settings = Settings()
