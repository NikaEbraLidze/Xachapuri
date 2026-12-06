import hmac
import json

import httpx
import stripe
from fastapi import FastAPI, Header, HTTPException, Request

from .authorization import AuthorizationError, verify_authorization_token
from .config import PaymentSettings
from .events import InvalidProviderEvent, parse_flitt_callback, parse_stripe_webhook
from .invoice_evidence import build_invoice_report, fingerprint_pdf, verify_invoice_upload_token
from .models import (
    CheckoutLink,
    CheckoutRequest,
    InvoiceEvidenceReport,
    InvoiceEvidenceSubmission,
    PaymentEvent,
    RefundRequest,
    StoredOrder,
)
from .providers import FlittProvider, PaymentProviderError, StripeProvider
from .repository import OrderConflict, PaymentRepository, UnknownOrder
from .tax_registry import RevenueServiceTaxpayerClient

settings = PaymentSettings()
repository = PaymentRepository(settings.gaia_database_path)
taxpayer_registry = RevenueServiceTaxpayerClient(settings)
app = FastAPI(
    title="GAIA Payment Service",
    description="Sandbox checkout, verified provider events, status lookup, and refunds.",
    version="0.2.0",
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "payments"}


@app.post("/v1/checkouts", response_model=CheckoutLink)
async def create_checkout(request: CheckoutRequest) -> CheckoutLink:
    order = request.order
    if order.route not in settings.enabled_payment_routes:
        raise HTTPException(409, "Order provider does not match this service's configured profile")
    authorization_secret = _secret(settings.gaia_authorization_secret)
    try:
        verify_authorization_token(
            request.authorization_token,
            order,
            secret=authorization_secret,
        )
        order.validate_total()
    except (AuthorizationError, ValueError) as exc:
        raise HTTPException(403, str(exc)) from exc

    try:
        created, stored = repository.reserve_checkout(order)
    except OrderConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    if stored.status == "awaiting_customer" and stored.checkout_url:
        return CheckoutLink(
            order_id=order.order_id,
            provider=order.route,
            provider_reference=stored.provider_reference or order.order_id,
            checkout_url=stored.checkout_url,
        )
    if stored.status not in {"creating", "pending"}:
        raise HTTPException(409, f"Order is already {stored.status}")
    if not created and stored.status == "pending" and stored.provider_reference:
        raise HTTPException(409, "Checkout is pending. Check provider status before retrying.")

    provider = _provider(order.route)
    try:
        checkout = await provider.create_checkout(order)
    except (
        httpx.HTTPError,
        stripe.StripeError,
        PaymentProviderError,
    ) as exc:
        repository.mark_pending(order.order_id)
        raise HTTPException(
            502, "Provider checkout is uncertain. Check order status before retrying."
        ) from exc
    repository.mark_checkout_created(
        order.order_id,
        checkout.provider_reference,
        checkout.checkout_url,
    )
    return checkout


@app.get("/v1/orders/{order_id}", response_model=StoredOrder)
async def get_order(order_id: str) -> StoredOrder:
    try:
        stored = repository.get_order(order_id)
    except UnknownOrder as exc:
        raise HTTPException(404, "Order was not found") from exc
    can_query_provider = stored.order.route == "flitt" or stored.provider_reference is not None
    if (
        stored.status in {"creating", "awaiting_customer", "pending", "refund_pending"}
        and can_query_provider
    ):
        try:
            status = await _provider(stored.order.route).get_status(
                stored.order,
                **(
                    {"provider_reference": stored.provider_reference}
                    if stored.order.route == "stripe"
                    else {}
                ),
            )
            event = PaymentEvent(
                event_id=(
                    f"status:{status.provider}:{status.provider_reference}:{status.status}:"
                    f"{status.amount_minor}:{status.currency}"
                ),
                order_id=status.order_id,
                authorization_id=stored.order.authorization_id,
                provider=status.provider,
                provider_reference=status.provider_reference,
                status=status.status,
                amount_minor=status.amount_minor,
                currency=status.currency,
            )
            repository.apply_event(event)
            stored = repository.get_order(order_id)
        except (
            PaymentProviderError,
            stripe.StripeError,
            httpx.HTTPError,
        ) as exc:
            raise HTTPException(502, "Provider status could not be confirmed") from exc
        except OrderConflict as exc:
            raise HTTPException(409, str(exc)) from exc
    return stored


@app.post("/v1/webhooks/flitt")
async def flitt_webhook(request: Request) -> dict[str, object]:
    try:
        payload = await request.json()
        event = parse_flitt_callback(
            payload,
            secret=settings.flitt_secret_key.get_secret_value(),
            expected_merchant_id=settings.flitt_merchant_id,
        )
        applied = repository.apply_event(event)
    except InvalidProviderEvent as exc:
        raise HTTPException(400, str(exc)) from exc
    except (UnknownOrder, OrderConflict) as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, "Flitt callback body is invalid") from exc
    return {"received": True, "applied": applied}


@app.post("/v1/webhooks/stripe")
async def stripe_webhook(
    request: Request,
    signature: str = Header(alias="Stripe-Signature"),
) -> dict[str, object]:
    webhook_secret = _secret(settings.stripe_webhook_secret)
    try:
        event = parse_stripe_webhook(
            await request.body(),
            signature_header=signature,
            webhook_secret=webhook_secret,
        )
        if event is None:
            return {"received": True, "applied": False, "ignored": True}
        applied = repository.apply_event(event)
    except InvalidProviderEvent as exc:
        raise HTTPException(400, str(exc)) from exc
    except (UnknownOrder, OrderConflict) as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"received": True, "applied": applied}


def _verify_invoice_capability(order_id: str, token: str) -> StoredOrder:
    try:
        stored = repository.get_order(order_id)
    except UnknownOrder as exc:
        raise HTTPException(404, "Order was not found") from exc
    secret = _secret(settings.gaia_authorization_secret)
    if not verify_invoice_upload_token(token, stored.order, secret=secret):
        raise HTTPException(403, "Invoice upload authorization is invalid or expired")
    return stored


@app.post(
    "/v1/orders/{order_id}/invoice-evidence",
    response_model=InvoiceEvidenceReport,
)
async def submit_invoice_evidence(
    order_id: str,
    submission: InvoiceEvidenceSubmission,
    invoice_token: str = Header(alias="X-GAIA-Invoice-Token"),
) -> InvoiceEvidenceReport:
    stored = _verify_invoice_capability(order_id, invoice_token)
    if stored.status != "paid":
        raise HTTPException(
            409, "Invoice evidence can only be submitted after payment is confirmed"
        )
    try:
        document_sha256 = fingerprint_pdf(submission.document_pdf_base64)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    taxpayer = await taxpayer_registry.verify(submission.seller_tax_id)
    report = build_invoice_report(
        stored.order,
        submission,
        taxpayer=taxpayer,
        document_sha256=document_sha256,
    )
    sanitized_submission = submission.model_dump(mode="json")
    sanitized_submission.pop("document_pdf_base64", None)
    sanitized_submission["document_sha256"] = document_sha256
    canonical_submission = json.dumps(
        sanitized_submission,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    try:
        _created, saved_report = repository.save_invoice_evidence(
            order_id, canonical_submission, report
        )
    except (UnknownOrder, OrderConflict) as exc:
        raise HTTPException(409, str(exc)) from exc
    return saved_report


@app.get(
    "/v1/orders/{order_id}/invoice-evidence",
    response_model=InvoiceEvidenceReport,
)
def get_invoice_evidence(
    order_id: str,
    invoice_token: str = Header(alias="X-GAIA-Invoice-Token"),
) -> InvoiceEvidenceReport:
    _verify_invoice_capability(order_id, invoice_token)
    report = repository.get_invoice_evidence(order_id)
    if report is None:
        raise HTTPException(404, "Invoice evidence has not been submitted")
    return report


@app.post("/v1/orders/{order_id}/refund", response_model=StoredOrder)
async def refund_order(
    order_id: str,
    body: RefundRequest,
    refund_token: str = Header(alias="X-GAIA-Refund-Token"),
) -> StoredOrder:
    expected_token = _secret(settings.gaia_refund_secret)
    if not hmac.compare_digest(refund_token, expected_token):
        raise HTTPException(403, "Refund authorization is invalid")
    try:
        stored = repository.begin_refund(order_id, body.refund_id)
    except UnknownOrder as exc:
        raise HTTPException(404, "Order was not found") from exc
    except OrderConflict as exc:
        raise HTTPException(409, str(exc)) from exc

    provider = _provider(stored.order.route)
    try:
        approved = await provider.refund(
            stored.order,
            provider_reference=stored.provider_reference,
            refund_id=body.refund_id,
            reason=body.reason,
        )
        if not approved:
            return repository.get_order(order_id)
        if stored.order.route == "flitt":
            status = await provider.get_status(stored.order)
            if status.status != "refunded":
                return repository.get_order(order_id)
            provider_reference = status.provider_reference
        else:
            provider_reference = stored.provider_reference or ""
        repository.apply_event(
            PaymentEvent(
                event_id=f"refund:{stored.order.route}:{body.refund_id}",
                order_id=order_id,
                authorization_id=stored.order.authorization_id,
                provider=stored.order.route,
                provider_reference=provider_reference,
                status="refunded",
                amount_minor=stored.order.total_minor,
                currency=stored.order.currency,
            )
        )
        return repository.get_order(order_id)
    except (
        PaymentProviderError,
        stripe.StripeError,
        httpx.HTTPError,
    ) as exc:
        raise HTTPException(
            502, "Refund outcome is uncertain. Retry with the same refund_id."
        ) from exc
    except OrderConflict as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get("/v1/profile")
def profile() -> dict[str, object]:
    return {
        "mandate_backend": settings.mandate_backend,
        "payment_provider": settings.payment_provider,
        "enabled_payment_providers": list(settings.enabled_payment_routes),
        "autopay_providers": ["stripe"] if settings.stripe_test_autopay_enabled else [],
        "mode": "sandbox",
        "autopay_enabled": (
            "stripe" in settings.enabled_payment_routes and settings.stripe_test_autopay_enabled
        ),
    }


def _provider(route: str | None = None) -> FlittProvider | StripeProvider:
    selected_route = route or settings.payment_provider
    if selected_route == "flitt":
        return FlittProvider(settings)
    if selected_route == "stripe":
        return StripeProvider(settings)
    raise HTTPException(503, "This payment service only handles Flitt or Stripe")


def _secret(value: object) -> str:
    if value is None:
        raise HTTPException(503, "Required payment-service secret is not configured")
    return value.get_secret_value()
