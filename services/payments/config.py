from typing import Literal

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class PaymentSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mandate_backend: Literal["bank_managed", "solana_devnet"] = "bank_managed"
    payment_provider: Literal["flitt", "stripe", "solana_devnet"] = "flitt"
    flitt_merchant_id: int = 1549901
    flitt_secret_key: SecretStr = SecretStr("test")
    flitt_api_base_url: str = "https://pay.flitt.com"
    stripe_secret_key: SecretStr | None = None
    stripe_webhook_secret: SecretStr | None = None
    checkout_success_url: str = "http://localhost:5173/checkout/success"
    checkout_cancel_url: str = "http://localhost:5173/checkout/cancel"

    @model_validator(mode="after")
    def require_sandbox_profile(self) -> "PaymentSettings":
        if self.mandate_backend == "solana_devnet" or self.payment_provider == "solana_devnet":
            raise ValueError("Solana checkout is handled by Ibrahim's Devnet adapter")
        if self.payment_provider == "stripe":
            secret = self.stripe_secret_key.get_secret_value() if self.stripe_secret_key else ""
            if not secret.startswith("sk_test_"):
                raise ValueError("PAYMENT_PROVIDER=stripe requires a Stripe test-mode secret")
        if self.payment_provider == "flitt":
            key = self.flitt_secret_key.get_secret_value()
            if key != "test":
                raise ValueError("This starter accepts Flitt sandbox credentials only")
        return self
