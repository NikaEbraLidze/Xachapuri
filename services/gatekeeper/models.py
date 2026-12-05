from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Mandate(StrictModel):
    mandate_id: str = Field(min_length=1)
    version: int = Field(ge=1)
    allowed_merchants: list[str] = Field(min_length=1)
    allowed_skus: list[str] = Field(min_length=1)
    max_order_minor: int = Field(gt=0)
    currency: Literal["GEL"]
    expires_at: datetime


class PurchaseItem(StrictModel):
    sku: str = Field(min_length=1)
    name: str = Field(min_length=1)
    quantity: int = Field(ge=1)
    unit_price_minor: int = Field(ge=0)


class PurchaseIntent(StrictModel):
    order_id: str = Field(min_length=1)
    mandate_id: str = Field(min_length=1)
    mandate_version: int = Field(ge=1)
    quote_id: str = Field(min_length=1)
    quote_digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    merchant_id: str = Field(min_length=1)
    route: Literal["flitt", "stripe", "solana_devnet"]
    currency: Literal["GEL"]
    items: list[PurchaseItem] = Field(min_length=1)
    delivery_minor: int = Field(ge=0)
    total_minor: int = Field(ge=0)
    quote_expires_at: datetime


class EvaluationRequest(StrictModel):
    mandate: Mandate
    intent: PurchaseIntent
    now: datetime | None = None


class EvaluationResult(StrictModel):
    outcome: Literal["allow", "review", "block"]
    reasons: list[str]
    order_id: str
    quote_id: str
    total_minor: int
    currency: str
    route: str
    authorization_issued: Literal[False] = False
