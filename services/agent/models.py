from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from services.gatekeeper.models import EvaluationResult, Mandate, PurchaseIntent
from services.merchant.models import PaymentRoute, Quote, is_known_delivery_city

AuditActor = Literal["customer", "agent", "veriguard", "payment", "system"]
OrderState = Literal[
    "requested",
    "quoted",
    "awaiting_review",
    "authorized",
    "paid",
    "declined",
    "refund_initiated",
    "refunded",
    "rejected_by_customer",
    "blocked",
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AuditEntry(StrictModel):
    """Mirrors apps/wallet/src/types.ts AuditEntry for direct UI replay."""

    at: str
    actor: AuditActor
    event: str
    detail: str | None = None


class WalletDecision(StrictModel):
    """Mirrors apps/wallet/src/types.ts Decision."""

    outcome: Literal["allow", "review", "block"]
    reason_codes: list[str]
    decided_at: str


class ScreeningVerdict(StrictModel):
    allowed: bool
    risk_score: float = Field(ge=0.0, le=1.0)
    reasons: list[str] = Field(default_factory=list)
    screener: Literal["local_heuristic", "veriguard_http"] = "local_heuristic"
    latency_ms: float = Field(ge=0.0)


class ScreenedOffer(StrictModel):
    """Structured merchant offer AFTER passing InputScreen (raw untrusted text stripped)."""

    merchant_id: str
    merchant_name: str
    vat_registered: bool
    sku: str
    name: str
    category: str
    attributes: dict[str, Any] = Field(default_factory=dict)
    stock_qty: int = Field(ge=0)
    in_stock: bool
    unit_price_minor: int = Field(ge=0)
    delivery_minor: int = Field(ge=0)
    total_minor: int = Field(ge=0)
    currency: Literal["GEL"] = "GEL"
    supported_routes: list[PaymentRoute] = Field(min_length=1)
    source: str
    screening: ScreeningVerdict


class QuarantinedOffer(StrictModel):
    """Flagged merchant offer quarantined before reaching the shopping LLM."""

    merchant_id: str
    merchant_name: str
    sku: str
    name: str
    total_minor: int = Field(ge=0)
    currency: Literal["GEL"] = "GEL"
    screening: ScreeningVerdict
    payment_calls_made: Literal[0] = 0


class ReplanEvent(StrictModel):
    at: str
    trigger: str
    from_sku: str | None = None
    to_sku: str | None = None
    detail_ka: str


class AgentRunMetrics(StrictModel):
    model: str
    mode: Literal["gemini", "deterministic"]
    llm_calls: int = Field(ge=0)
    tool_calls: int = Field(ge=0)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)
    latency_ms: float = Field(ge=0.0)
    screening_latency_ms: float = Field(ge=0.0)
    quarantined_count: int = Field(ge=0)
    estimated_cost_per_order_usd: float = Field(ge=0.0)
    estimated_cost_per_1000_orders_usd: float = Field(ge=0.0)


class ShopRequest(StrictModel):
    text_ka: str = Field(min_length=1, max_length=2000)
    mandate: Mandate
    route: PaymentRoute = "flitt"
    delivery_city: str = Field(default="Tbilisi", min_length=1, max_length=64)

    @field_validator("delivery_city")
    @classmethod
    def _known_city(cls, value: str) -> str:
        if not is_known_delivery_city(value):
            raise ValueError(f"Delivery is not available to '{value}'.")
        return value

    include_public_api: bool = False
    order_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")
    request_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,64}$")
    now: datetime | None = None


class RecheckRequest(StrictModel):
    order_id: str = Field(min_length=1)
    now: datetime | None = None


class AgentRunResult(StrictModel):
    order_id: str
    request_id: str
    text_ka: str
    explanation_ka: str
    state: OrderState
    mandate: Mandate
    selected_offer: ScreenedOffer | None = None
    compared_offers: list[ScreenedOffer] = Field(default_factory=list)
    quarantined_offers: list[QuarantinedOffer] = Field(default_factory=list)
    quote: Quote | None = None
    intent: PurchaseIntent | None = None
    previous_intent: PurchaseIntent | None = None
    evaluation: EvaluationResult | None = None
    decision: WalletDecision | None = None
    replan_events: list[ReplanEvent] = Field(default_factory=list)
    audit: list[AuditEntry] = Field(default_factory=list)
    metrics: AgentRunMetrics
    payment_calls_made: Literal[0] = 0
