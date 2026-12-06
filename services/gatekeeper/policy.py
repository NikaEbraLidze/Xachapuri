import hashlib
import json
from datetime import UTC, datetime

from .models import EvaluationRequest, EvaluationResult, Mandate, Outcome, PurchaseIntent

# Reasons a person may override by approving the exact quote. Every other reason blocks.
REVIEW_REASONS = frozenset({"order_over_limit"})


def quote_digest(intent: PurchaseIntent) -> str:
    """SHA-256 of the canonical purchase intent, used to bind consent to one exact quote."""
    canonical = json.dumps(
        intent.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def policy_reasons(mandate: Mandate, intent: PurchaseIntent, now: datetime) -> list[str]:
    reasons: list[str] = []
    if intent.deliver_by is not None and (
        intent.delivery_date is None or intent.delivery_date > intent.deliver_by
    ):
        reasons.append("delivery_deadline_missed")
    if intent.mandate_id != mandate.mandate_id:
        reasons.append("mandate_id_mismatch")
    if intent.mandate_version != mandate.version:
        reasons.append("mandate_version_mismatch")
    if intent.currency != mandate.currency:
        reasons.append("currency_mismatch")
    if intent.merchant_id not in mandate.allowed_merchants:
        reasons.append("merchant_not_allowed")
    if any(item.sku not in mandate.allowed_skus for item in intent.items):
        reasons.append("item_not_allowed")
    if intent.total_minor > mandate.max_order_minor:
        reasons.append("order_over_limit")
    if intent.quote_expires_at <= now:
        reasons.append("quote_expired")
    if mandate.expires_at <= now:
        reasons.append("mandate_expired")

    calculated_total = sum(item.quantity * item.unit_price_minor for item in intent.items)
    calculated_total += intent.delivery_minor
    if calculated_total != intent.total_minor:
        reasons.append("total_mismatch")
    return reasons


def classify(reasons: list[str]) -> Outcome:
    if any(reason not in REVIEW_REASONS for reason in reasons):
        return "block"
    if reasons:
        return "review"
    return "allow"


def evaluate_purchase(request: EvaluationRequest) -> EvaluationResult:
    """Evaluate a demo quote against its supplied mandate without issuing authority."""
    intent = request.intent
    reasons = policy_reasons(request.mandate, intent, request.now or datetime.now(UTC))
    return EvaluationResult(
        outcome=classify(reasons),
        reasons=reasons,
        order_id=intent.order_id,
        quote_id=intent.quote_id,
        total_minor=intent.total_minor,
        currency=intent.currency,
        route=intent.route,
    )
