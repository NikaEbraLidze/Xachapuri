import hashlib
from collections.abc import Mapping

import stripe

from .models import PaymentEvent
from .signatures import verify_flitt_signature


class InvalidProviderEvent(ValueError):
    """A payment notification failed verification or is not supported."""


def parse_flitt_callback(
    payload: Mapping[str, object], *, secret: str, expected_merchant_id: int
) -> PaymentEvent:
    if not verify_flitt_signature(payload, secret):
        raise InvalidProviderEvent("Flitt callback signature is invalid")

    try:
        merchant_id = int(str(payload["merchant_id"]))
        order_id = str(payload["order_id"])
        payment_id = str(payload["payment_id"])
        amount = int(str(payload["amount"]))
        currency = str(payload["currency"])
        order_status = str(payload["order_status"])
        authorization_id = str(payload["merchant_data"])
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidProviderEvent("Flitt callback is missing required fields") from exc

    if merchant_id != expected_merchant_id:
        raise InvalidProviderEvent("Flitt callback merchant does not match configuration")
    if not authorization_id:
        raise InvalidProviderEvent("Flitt callback is missing its GAIA authorization ID")

    status_map = {
        "approved": "paid",
        "declined": "declined",
        "expired": "expired",
        "reversed": "refunded",
        "created": "pending",
        "processing": "pending",
    }
    response_code = str(payload.get("response_code") or "")
    status = (
        "declined"
        if order_status == "processing" and response_code
        else status_map.get(order_status)
    )
    if status is None:
        raise InvalidProviderEvent("Flitt callback contains an unsupported order status")

    event_data = "|".join(
        str(payload.get(key, ""))
        for key in (
            "payment_id",
            "order_status",
            "response_code",
            "reversal_amount",
            "amount",
        )
    )
    return PaymentEvent(
        event_id="flitt:" + hashlib.sha256(event_data.encode()).hexdigest(),
        order_id=order_id,
        authorization_id=authorization_id,
        provider="flitt",
        provider_reference=payment_id,
        status=status,
        amount_minor=amount,
        currency=currency,
    )


def parse_stripe_webhook(
    payload: bytes, *, signature_header: str, webhook_secret: str
) -> PaymentEvent | None:
    try:
        event = stripe.Webhook.construct_event(payload, signature_header, webhook_secret)
    except (stripe.SignatureVerificationError, ValueError) as exc:
        raise InvalidProviderEvent("Stripe webhook signature is invalid") from exc

    event_type = event["type"]
    data = event["data"]["object"]
    status_map = {
        "checkout.session.completed": "paid",
        "checkout.session.async_payment_succeeded": "paid",
        "checkout.session.async_payment_failed": "declined",
        "checkout.session.expired": "expired",
    }
    status = status_map.get(event_type)
    if status is None:
        return None

    if event_type == "checkout.session.completed" and data.get("payment_status") != "paid":
        status = "pending"

    order_id = data.get("client_reference_id") or data.get("metadata", {}).get("order_id")
    if not order_id:
        raise InvalidProviderEvent("Stripe checkout event is missing the GAIA order ID")
    authorization_id = data.get("metadata", {}).get("authorization_id")
    if not authorization_id:
        raise InvalidProviderEvent("Stripe checkout event is missing its GAIA authorization ID")

    amount = data.get("amount_total")
    currency = data.get("currency")
    if amount is None or not currency:
        raise InvalidProviderEvent("Stripe checkout event is missing its amount or currency")

    return PaymentEvent(
        event_id=str(event["id"]),
        order_id=str(order_id),
        authorization_id=str(authorization_id),
        provider="stripe",
        provider_reference=str(data["id"]),
        status=status,
        amount_minor=int(amount),
        currency=str(currency).upper(),
    )
