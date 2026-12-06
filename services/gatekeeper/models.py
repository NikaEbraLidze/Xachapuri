from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Route = Literal["flitt", "stripe", "solana_devnet"]
Outcome = Literal["allow", "review", "block"]
OrderStatus = Literal[
    "blocked",
    "review",
    "rejected",
    "authorized",
    "authorization_expired",
    "revoked",
    "superseded",
    "submitted",
    "payment_pending",
    "payment_rejected",
    "paid",
    "declined",
    "expired",
    "refunded",
]
DIGEST_PATTERN = r"^[a-f0-9]{64}$"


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


class MandateGrant(Mandate):
    """A bank-managed mandate the customer or CFO grants to one shopping agent."""

    principal_type: Literal["customer", "cfo"]
    principal_id: str = Field(min_length=1)
    agent_id: str = Field(min_length=1)
    allowed_routes: list[Route] = Field(min_length=1)
    daily_order_limit: int = Field(ge=1)
    daily_spend_limit_minor: int | None = Field(default=None, gt=0)


class PurchaseItem(StrictModel):
    sku: str = Field(min_length=1)
    name: str = Field(min_length=1)
    quantity: int = Field(ge=1)
    unit_price_minor: int = Field(ge=0)


class PurchaseIntent(StrictModel):
    delivery_date: date | None = None
    deliver_by: date | None = None
    order_id: str = Field(min_length=1)
    mandate_id: str = Field(min_length=1)
    mandate_version: int = Field(ge=1)
    agent_id: str | None = Field(default=None, min_length=1)
    quote_id: str = Field(min_length=1)
    quote_digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    merchant_id: str = Field(min_length=1)
    seller_tax_id: str | None = Field(default=None, min_length=1, max_length=32)
    seller_vat_registered: bool | None = None
    route: Route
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
    outcome: Outcome
    reasons: list[str]
    order_id: str
    quote_id: str
    total_minor: int
    currency: str
    route: str
    authorization_issued: Literal[False] = False


class DailyUsage(StrictModel):
    day: str
    orders: int
    spend_minor: int


class MandateRecord(StrictModel):
    mandate: MandateGrant
    status: Literal["active", "revoked"]
    created_at: datetime
    revoked_at: datetime | None = None
    revocation_reason: str | None = None
    usage_today: DailyUsage


class RevokeRequest(StrictModel):
    reason: str = Field(default="customer_revoked", min_length=1, max_length=200)


class AuthorizationSummary(StrictModel):
    """VeriGuard's record of single-use payment authority.

    The signed payment token is never returned to callers. VeriGuard mints it at checkout
    and sends it straight to the payment service.
    """

    authorization_id: str
    status: Literal["issued", "consumed", "revoked", "expired"]
    amount_minor: int
    currency: Literal["GEL"] = "GEL"
    route: Route
    quote_digest: str = Field(pattern=DIGEST_PATTERN)
    issued_at: datetime
    expires_at: datetime


class ReservationSummary(StrictModel):
    amount_minor: int
    day: str
    status: Literal["held", "captured", "released"]


class Decision(StrictModel):
    decision_id: str
    order_id: str
    mandate_id: str
    mandate_version: int
    quote_id: str
    quote_digest: str = Field(pattern=DIGEST_PATTERN)
    merchant_id: str
    route: Route
    currency: Literal["GEL"] = "GEL"
    total_minor: int
    outcome: Outcome
    reasons: list[str]
    status: OrderStatus
    decided_at: datetime
    authorization: AuthorizationSummary | None = None
    reservation: ReservationSummary | None = None
    provider_reference: str | None = None
    checkout_url: str | None = None


class ReviewRequest(StrictModel):
    action: Literal["approve", "reject"]
    quote_digest: str = Field(pattern=DIGEST_PATTERN)
    reviewer_id: str = Field(min_length=1, max_length=100)


class CheckoutResult(StrictModel):
    order_id: str
    authorization_id: str
    status: OrderStatus
    provider: Literal["flitt", "stripe"]
    provider_reference: str
    checkout_url: str


class AuditEvent(StrictModel):
    event_id: int
    at: datetime
    type: str
    order_id: str | None = None
    mandate_id: str | None = None
    data: dict[str, Any]


class UntrustedContent(BaseModel):
    model_config = ConfigDict(extra="ignore")

    raw_description: str | None = None
    seller_notes: str | None = None


class ScreenOffer(BaseModel):
    """A merchant offer to screen. Accepts a full merchant-offer object; only the
    identifiers and the vendor-written text are read."""

    model_config = ConfigDict(extra="ignore")

    merchant_id: str = Field(min_length=1, max_length=100)
    sku: str = Field(min_length=1, max_length=100)
    name: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    untrusted_content: UntrustedContent = Field(default_factory=UntrustedContent)


class ScreeningRequest(StrictModel):
    offers: list[ScreenOffer] = Field(min_length=1, max_length=50)


class FieldVerdict(StrictModel):
    field: str
    score: float | None
    flagged: bool
    error: str | None = None
    # Questions whose probability reached the threshold: "injection", "offsite_payment".
    flags: list[str] = []


class OfferVerdict(StrictModel):
    merchant_id: str
    sku: str
    verdict: Literal["clean", "quarantined"]
    score: float | None
    fields: list[FieldVerdict]


class ScreeningResult(StrictModel):
    screening_id: str
    model: str
    threshold: float
    offers: list[OfferVerdict]
    latency_ms: float
