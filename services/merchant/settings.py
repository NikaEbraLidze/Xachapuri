from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class MerchantSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    merchant_host: str = Field(default="0.0.0.0", alias="MERCHANT_HOST")
    merchant_port: int = Field(default=8004, alias="MERCHANT_PORT")
    merchant_db_path: str = Field(
        default=str(Path(__file__).resolve().parent / "data" / "merchant.db"),
        alias="MERCHANT_DB_PATH",
    )
    # Required to enable /admin/*; every request must send the configured admin token.
    merchant_admin_token: str | None = Field(default=None, alias="MERCHANT_ADMIN_TOKEN")
    merchant_quote_ttl_seconds: int = Field(default=300, alias="MERCHANT_QUOTE_TTL_SECONDS")
    merchant_public_api_enabled: bool = Field(default=True, alias="MERCHANT_PUBLIC_API_ENABLED")
    merchant_fakestore_base_url: str = Field(
        default="https://fakestoreapi.com",
        alias="MERCHANT_FAKESTORE_BASE_URL",
    )
    merchant_dummyjson_base_url: str = Field(
        default="https://dummyjson.com",
        alias="MERCHANT_DUMMYJSON_BASE_URL",
    )
    merchant_public_api_timeout_seconds: float = Field(
        default=5.0,
        alias="MERCHANT_PUBLIC_API_TIMEOUT_SECONDS",
    )
    merchant_public_api_cache_ttl_seconds: int = Field(
        default=600,
        alias="MERCHANT_PUBLIC_API_CACHE_TTL_SECONDS",
    )
    # Fixed documented demo FX conversion: 1 USD = 270 tetri (2.70 GEL)
    merchant_usd_to_gel_tetri_rate: int = Field(
        default=270,
        alias="MERCHANT_USD_TO_GEL_TETRI_RATE",
    )
    merchant_default_delivery_minor: int = Field(
        default=500,
        alias="MERCHANT_DEFAULT_DELIVERY_MINOR",
    )
    merchant_regional_delivery_minor: int = Field(
        default=1200,
        alias="MERCHANT_REGIONAL_DELIVERY_MINOR",
    )


settings = MerchantSettings()
