from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PaymentLineItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sku: str = Field(min_length=1)
    name: str = Field(min_length=1, max_length=200)
    quantity: int = Field(ge=1, le=99)
    unit_amount_minor: int = Field(gt=0)


class AuthorizedOrder(BaseModel):
    """Frozen order quote attached to a VeriGuard authorization."""

    model_config = ConfigDict(extra="forbid")

    order_id: str = Field(min_length=1, max_length=100)
    quote_id: str = Field(min_length=1, max_length=100)
    merchant_id: str = Field(min_length=1, max_length=100)
    seller_tax_id: str | None = Field(default=None, min_length=1, max_length=32)
    seller_vat_registered: bool | None = None
    currency: Literal["GEL"] = "GEL"
    line_items: list[PaymentLineItem] = Field(min_length=1)
    delivery_minor: int = Field(ge=0)
    total_minor: int = Field(gt=0)
    route: Literal["flitt", "stripe", "solana_devnet"]
    authorization_id: str = Field(min_length=1)

    def validate_total(self) -> None:
        calculated = (
            sum(item.quantity * item.unit_amount_minor for item in self.line_items)
            + self.delivery_minor
        )
        if calculated != self.total_minor:
            raise ValueError("Payment total does not match the authorized quote")


class CheckoutLink(BaseModel):
    order_id: str
    provider: Literal["flitt", "stripe", "solana_devnet"]
    provider_reference: str
    checkout_url: str
    status: Literal["awaiting_customer"] = "awaiting_customer"


class ProviderPaymentStatus(BaseModel):
    order_id: str
    provider: Literal["flitt", "stripe", "solana_devnet"]
    provider_reference: str
    status: Literal["pending", "paid", "declined", "expired", "refunded"]
    amount_minor: int
    currency: str


class PaymentEvent(BaseModel):
    event_id: str
    order_id: str
    authorization_id: str | None = None
    provider: Literal["flitt", "stripe", "solana_devnet"]
    provider_reference: str
    status: Literal["pending", "paid", "declined", "expired", "refunded"]
    amount_minor: int
    currency: str


class CheckoutRequest(BaseModel):
    order: AuthorizedOrder
    authorization_token: str = Field(min_length=20)


class StoredOrder(BaseModel):
    order: AuthorizedOrder
    status: Literal[
        "creating",
        "awaiting_customer",
        "pending",
        "paid",
        "declined",
        "expired",
        "refund_pending",
        "refunded",
    ]
    provider_reference: str | None = None
    checkout_url: str | None = None
    updated_at: datetime


class RefundRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)
    refund_id: str = Field(min_length=8, max_length=80)


class InvoiceLineItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sku: str = Field(min_length=1, max_length=100)
    quantity: int = Field(ge=1, le=99)
    unit_amount_minor: int = Field(ge=0)


class InvoiceEvidenceSubmission(BaseModel):
    """Invoice fields transcribed from a PDF; the uploaded PDF is fingerprinted, not retained."""

    model_config = ConfigDict(extra="forbid")

    invoice_number: str = Field(min_length=1, max_length=100)
    seller_tax_id: str = Field(min_length=1, max_length=32)
    seller_vat_registered: bool | None = None
    currency: Literal["GEL"] = "GEL"
    line_items: list[InvoiceLineItem] = Field(min_length=1, max_length=50)
    delivery_minor: int = Field(ge=0)
    total_minor: int = Field(ge=0)
    vat_minor: int | None = Field(default=None, ge=0)
    document_pdf_base64: str = Field(min_length=16, max_length=7_000_000)


class InvoiceMatchCheck(BaseModel):
    code: str
    passed: bool
    expected: str | int | None = None
    actual: str | int | None = None


class TaxpayerVerification(BaseModel):
    status: Literal["verified", "not_configured", "unavailable", "mismatch"]
    tax_id: str
    taxpayer_name: str | None = None
    vat_registered: bool | None = None
    vat_registration_date: str | None = None
    checked_at: datetime | None = None


class InvoiceEvidenceReport(BaseModel):
    order_id: str
    invoice_number: str
    revision: int = Field(ge=1)
    match_status: Literal["matched", "needs_review"]
    checks: list[InvoiceMatchCheck]
    taxpayer: TaxpayerVerification
    vat_minor: int | None = Field(default=None, ge=0)
    document_sha256: str
    document_retained: Literal[False] = False
    created_at: datetime
