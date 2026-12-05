from datetime import UTC, datetime

from .models import EvaluationRequest, EvaluationResult


def evaluate_purchase(request: EvaluationRequest) -> EvaluationResult:
    """Evaluate a demo quote against its supplied mandate without issuing authority."""
    mandate = request.mandate
    intent = request.intent
    now = request.now or datetime.now(UTC)
    reasons: list[str] = []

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

    hard_failures = {
        "mandate_id_mismatch",
        "mandate_version_mismatch",
        "currency_mismatch",
        "merchant_not_allowed",
        "item_not_allowed",
        "quote_expired",
        "mandate_expired",
        "total_mismatch",
    }
    if any(reason in hard_failures for reason in reasons):
        outcome = "block"
    elif reasons:
        outcome = "review"
    else:
        outcome = "allow"

    return EvaluationResult(
        outcome=outcome,
        reasons=reasons,
        order_id=intent.order_id,
        quote_id=intent.quote_id,
        total_minor=intent.total_minor,
        currency=intent.currency,
        route=intent.route,
    )
