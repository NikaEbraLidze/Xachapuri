from typing import Literal
from urllib.parse import urlparse

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from contracts.payment_profiles import enabled_routes


class PaymentSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mandate_backend: Literal["bank_managed", "solana_devnet"] = "bank_managed"
    payment_provider: Literal["flitt", "stripe", "solana_devnet"] = "flitt"
    payment_enabled_providers: str | None = None

    @property
    def enabled_payment_routes(self) -> tuple[str, ...]:
        return tuple(route for route in enabled_routes(self.payment_provider, self.payment_enabled_providers)
                     if route != "solana_devnet")

    flitt_merchant_id: int = 1549901
    flitt_secret_key: SecretStr = SecretStr("test")
    flitt_api_base_url: str = "https://pay.flitt.com"
    stripe_secret_key: SecretStr | None = None
    stripe_webhook_secret: SecretStr | None = None
    stripe_test_autopay_enabled: bool = False
    gaia_authorization_secret: SecretStr | None = None
    gaia_refund_secret: SecretStr | None = None
    rs_ge_service_url: str = "https://services.rs.ge/taxservice/taxpayerservice.asmx"
    rs_ge_username: SecretStr | None = None
    rs_ge_password: SecretStr | None = None
    gaia_database_path: str = ".data/gaia.sqlite3"
    payment_public_base_url: str | None = None
    checkout_success_url: str = "http://localhost:5173/checkout/success"
    checkout_cancel_url: str = "http://localhost:5173/checkout/cancel"

    @model_validator(mode="after")
    def require_sandbox_profile(self) -> "PaymentSettings":
        routes = self.enabled_payment_routes
        if self.stripe_test_autopay_enabled and "stripe" not in routes:
            raise ValueError("STRIPE_TEST_AUTOPAY_ENABLED requires an enabled Stripe route")
        if self.mandate_backend == "solana_devnet" or self.payment_provider == "solana_devnet":
            raise ValueError("Solana checkout is handled by Ibrahim's Devnet adapter")
        if "stripe" in routes:
            secret = self.stripe_secret_key.get_secret_value() if self.stripe_secret_key else ""
            if not secret.startswith("sk_test_"):
                raise ValueError("PAYMENT_PROVIDER=stripe requires a Stripe test-mode secret")
        if "flitt" in routes:
            key = self.flitt_secret_key.get_secret_value()
            if key != "test":
                raise ValueError("This starter accepts Flitt sandbox credentials only")
        for name, configured in (
            ("GAIA_AUTHORIZATION_SECRET", self.gaia_authorization_secret),
            ("GAIA_REFUND_SECRET", self.gaia_refund_secret),
        ):
            if configured is not None and len(configured.get_secret_value()) < 32:
                raise ValueError(f"{name} must contain at least 32 characters")
        if self.payment_public_base_url:
            parsed_url = urlparse(self.payment_public_base_url)
            if parsed_url.scheme != "https" or not parsed_url.netloc or parsed_url.username:
                raise ValueError("PAYMENT_PUBLIC_BASE_URL must be an HTTPS URL")
        return self
