from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MandateStatusResponse(StrictModel):
    mandate_pda: str
    owner: str
    executor: str
    merchant: str
    mint: str
    vault: str
    mandate_id_hash: str
    version: int
    max_order_minor: int
    daily_limit_minor: int
    spent_today_minor: int
    day_window: int
    expires_at: int
    revoked: bool
    revoked_at: int
    bump: int


class SolanaPaymentRequest(StrictModel):
    order_id: str = Field(min_length=1, max_length=100)
    mandate_id: str = Field(min_length=1, max_length=100)
    mandate_version: int = Field(default=1, ge=1)
    quote_digest: str = Field(min_length=1, max_length=128)
    amount_minor: int = Field(gt=0)
    merchant_pubkey: str | None = None
    mint: str | None = None


class SolanaReceipt(StrictModel):
    order_id: str
    route: Literal["solana_devnet"] = "solana_devnet"
    provider_reference: str
    mandate_pda: str
    order_receipt_pda: str
    merchant: str
    mint: str
    amount_minor: int
    merchant_credit_minor: int
    audit_commitment: str
    status: Literal["finalized"] = "finalized"
    timestamp: datetime


class RevokeMandateResponse(StrictModel):
    mandate_id: str
    mandate_pda: str
    signature: str
    revoked: Literal[True] = True


class ReceiptVerificationResponse(StrictModel):
    signature: str
    finalized: bool
    merchant: str
    mint: str
    expected_amount_minor: int
    credited_amount_minor: int
    verified: bool
