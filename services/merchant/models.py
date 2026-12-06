from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

PaymentRoute = Literal["flitt", "stripe", "solana_devnet"]
CatalogSource = Literal["fixture", "fakestoreapi", "dummyjson", "public_api"]
QuoteStatus = Literal["valid", "price_changed", "out_of_stock", "expired"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class UntrustedContent(StrictModel):
    trust_level: Literal["untrusted"] = "untrusted"
    raw_description: str = ""
    seller_notes: str | None = None


class MerchantProfile(StrictModel):
    merchant_id: str = Field(min_length=1)
    merchant_name: str = Field(min_length=1)
    vat_registered: bool
    tax_id_demo: str = Field(min_length=1)
    city: str = Field(min_length=1)
    default_delivery_minor: int = Field(ge=0)
    currency: Literal["GEL"] = "GEL"
    supported_routes: list[PaymentRoute] = Field(min_length=1)
    source: CatalogSource = "fixture"


class CatalogOffer(StrictModel):
    merchant_id: str = Field(min_length=1)
    merchant_name: str = Field(min_length=1)
    vat_registered: bool
    sku: str = Field(min_length=1)
    name: str = Field(min_length=1)
    category: str = Field(min_length=1)
    attributes: dict[str, Any] = Field(default_factory=dict)
    stock_qty: int = Field(ge=0)
    in_stock: bool
    unit_price_minor: int = Field(ge=0)
    delivery_minor: int = Field(ge=0)
    total_minor: int = Field(ge=0)
    currency: Literal["GEL"] = "GEL"
    supported_routes: list[PaymentRoute] = Field(min_length=1)
    source: CatalogSource
    untrusted_content: UntrustedContent


# Cities the demo merchants deliver to (English and Georgian spellings, lower-case).
KNOWN_DELIVERY_CITIES: frozenset[str] = frozenset(
    {
        "tbilisi",
        "თბილისი",
        "batumi",
        "ბათუმი",
        "kutaisi",
        "ქუთაისი",
        "rustavi",
        "რუსთავი",
        "zugdidi",
        "ზუგდიდი",
        "gori",
        "გორი",
        "poti",
        "ფოთი",
        "telavi",
        "თელავი",
        "mtskheta",
        "მცხეთა",
    }
)


def is_known_delivery_city(city: str) -> bool:
    return city.strip().lower() in KNOWN_DELIVERY_CITIES


class QuoteRequestItem(StrictModel):
    sku: str = Field(min_length=1)
    quantity: int = Field(ge=1, le=1000, strict=True)


class QuoteItem(StrictModel):
    sku: str = Field(min_length=1)
    name: str = Field(min_length=1)
    quantity: int = Field(ge=1)
    unit_price_minor: int = Field(ge=0)


class Quote(StrictModel):
    delivery_date: date | None = None
    quote_id: str = Field(min_length=1)
    quote_digest: str = Field(min_length=64, max_length=64)
    merchant_id: str = Field(min_length=1)
    seller_tax_id: str | None = Field(default=None, min_length=1, max_length=32)
    seller_vat_registered: bool | None = None
    currency: Literal["GEL"] = "GEL"
    items: list[QuoteItem] = Field(min_length=1)
    subtotal_minor: int = Field(ge=0)
    delivery_minor: int = Field(ge=0)
    total_minor: int = Field(ge=0)
    delivery_city: str = Field(min_length=1)
    supported_routes: list[PaymentRoute] = Field(min_length=1)
    status: QuoteStatus = "valid"
    created_at: datetime
    quote_expires_at: datetime


class QuoteRefreshResult(StrictModel):
    original_quote_id: str
    status: QuoteStatus
    reasons: list[str] = Field(default_factory=list)
    previous_total_minor: int = Field(ge=0)
    current_total_minor: int | None = Field(default=None, ge=0)
    price_delta_minor: int | None = None
    quote: Quote


class ScenarioState(StrictModel):
    delivery_overrides_minor: dict[str, int] = Field(default_factory=dict)
    stock_overrides: dict[str, int] = Field(default_factory=dict)
    malicious_enabled: bool = True
    force_expire_quotes: bool = False
    active_preset: str = "default"
