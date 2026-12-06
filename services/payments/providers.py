from urllib.parse import unquote_plus, urlencode, urlparse, urlsplit, urlunsplit

import httpx
import stripe

from .config import PaymentSettings
from .invoice_evidence import create_invoice_upload_token
from .models import AuthorizedOrder, CheckoutLink, ProviderPaymentStatus
from .signatures import flitt_signature, verify_flitt_signature


class PaymentProviderError(RuntimeError):
    """A provider rejected a checkout request or returned an invalid response."""


class FlittProvider:
    def __init__(self, settings: PaymentSettings) -> None:
        self.settings = settings

    async def create_checkout(self, order: AuthorizedOrder) -> CheckoutLink:
        if order.route != "flitt":
            raise ValueError("Order route does not match Flitt adapter")
        order.validate_total()
        invoice_token = _invoice_token(self.settings, order)
        parameters: dict[str, object] = {
            "version": "1.0.1",
            "order_id": order.order_id,
            "merchant_id": self.settings.flitt_merchant_id,
            "order_desc": f"GAIA tech shop order {order.order_id}",
            "amount": order.total_minor,
            "currency": order.currency,
            "delayed": "Y",
            "response_url": _order_return_url(
                self.settings.checkout_success_url, order, invoice_token=invoice_token
            ),
            "merchant_data": order.authorization_id,
        }
        if self.settings.payment_public_base_url:
            parameters["server_callback_url"] = (
                self.settings.payment_public_base_url.rstrip("/") + "/v1/webhooks/flitt"
            )
        parameters["signature"] = flitt_signature(
            parameters, self.settings.flitt_secret_key.get_secret_value()
        )
        endpoint = self.settings.flitt_api_base_url.rstrip("/") + "/api/checkout/url"
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(endpoint, json={"request": parameters})
        body = _flitt_response_body(response)
        checkout_url = body.get("checkout_url")
        parsed = urlparse(checkout_url or "")
        if (
            body.get("response_status") != "success"
            or parsed.scheme != "https"
            or parsed.netloc.lower() not in {"pay.flitt.com", "checkout.flitt.com"}
        ):
            raise PaymentProviderError("Flitt did not return a valid hosted checkout URL")
        return CheckoutLink(
            order_id=order.order_id,
            provider="flitt",
            provider_reference=str(body.get("payment_id") or order.order_id),
            checkout_url=checkout_url,
        )

    async def get_status(self, order: AuthorizedOrder) -> ProviderPaymentStatus:
        response = await self._flitt_request(
            "/api/status/order_id",
            {"version": "1.0.1", "order_id": order.order_id},
        )
        order_status = str(response.get("order_status", ""))
        response_code = str(response.get("response_code") or "")
        actual_amount = int(str(response.get("actual_amount") or response.get("amount") or 0))
        reversal_amount = int(str(response.get("reversal_amount") or 0))
        if order_status == "approved" and actual_amount > 0 and reversal_amount >= actual_amount:
            status = "refunded"
        elif order_status == "processing" and response_code:
            # Flitt delayed orders report a declined attempt as "processing"
            # until the order lifetime expires; the refusal code is definitive.
            status = "declined"
        else:
            status = {
                "created": "pending",
                "processing": "pending",
                "approved": "paid",
                "declined": "declined",
                "expired": "expired",
                "reversed": "refunded",
            }.get(order_status)
        if status is None:
            raise PaymentProviderError("Flitt returned an unsupported payment status")
        return ProviderPaymentStatus(
            order_id=order.order_id,
            provider="flitt",
            provider_reference=str(response.get("payment_id") or order.order_id),
            status=status,
            amount_minor=int(str(response.get("amount") or order.total_minor)),
            currency=str(response.get("currency") or order.currency),
        )

    async def refund(
        self,
        order: AuthorizedOrder,
        *,
        provider_reference: str | None,
        refund_id: str,
        reason: str,
    ) -> bool:
        response = await self._flitt_request(
            "/api/reverse/order_id",
            {
                "version": "1.0.1",
                "order_id": order.order_id,
                "amount": order.total_minor,
                "currency": order.currency,
                "reverse_id": refund_id,
                "comment": reason[:500],
            },
        )
        return response.get("reverse_status") == "approved"

    async def _flitt_request(self, path: str, parameters: dict[str, object]) -> dict[str, object]:
        parameters["merchant_id"] = self.settings.flitt_merchant_id
        parameters["signature"] = flitt_signature(
            parameters, self.settings.flitt_secret_key.get_secret_value()
        )
        endpoint = self.settings.flitt_api_base_url.rstrip("/") + path
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(endpoint, json={"request": parameters})
        body = _flitt_response_body(response)
        if (
            body.get("response_status") != "success"
            or not verify_flitt_signature(body, self.settings.flitt_secret_key.get_secret_value())
            or int(str(body.get("merchant_id", -1))) != self.settings.flitt_merchant_id
            or str(body.get("order_id", "")) != str(parameters["order_id"])
        ):
            raise PaymentProviderError("Flitt response failed signature or order verification")
        return body


class StripeProvider:
    def __init__(self, settings: PaymentSettings) -> None:
        self.settings = settings

    async def create_checkout(self, order: AuthorizedOrder) -> CheckoutLink:
        if order.route != "stripe":
            raise ValueError("Order route does not match Stripe adapter")
        order.validate_total()
        secret = self.settings.stripe_secret_key
        if secret is None:
            raise PaymentProviderError("Stripe test secret is not configured")
        api_key = secret.get_secret_value()
        invoice_token = _invoice_token(self.settings, order)
        if self.settings.stripe_test_autopay_enabled:
            if not api_key.startswith("sk_test_"):
                raise PaymentProviderError("Automatic payment requires a Stripe test key")
            intent = await stripe.PaymentIntent.create_async(
                amount=order.total_minor,
                currency=order.currency.lower(),
                payment_method="pm_card_visa",
                payment_method_types=["card"],
                confirm=True,
                off_session=True,
                metadata={
                    "order_id": order.order_id,
                    "authorization_id": order.authorization_id,
                    "quote_id": order.quote_id,
                },
                idempotency_key=f"gaia-autopay-{order.order_id}",
                api_key=api_key,
            )
            if intent.get("livemode") is not False:
                raise PaymentProviderError("Expected a sandbox PaymentIntent")
            return CheckoutLink(
                order_id=order.order_id,
                provider="stripe",
                provider_reference=intent.id,
                checkout_url=_order_return_url(
                    self.settings.checkout_success_url, order, invoice_token=invoice_token
                ),
            )
        line_items = [
            {
                "price_data": {
                    "currency": order.currency.lower(),
                    "unit_amount": item.unit_amount_minor,
                    "product_data": {"name": item.name, "metadata": {"sku": item.sku}},
                },
                "quantity": item.quantity,
            }
            for item in order.line_items
        ]
        if order.delivery_minor:
            line_items.append(
                {
                    "price_data": {
                        "currency": order.currency.lower(),
                        "unit_amount": order.delivery_minor,
                        "product_data": {"name": "Delivery"},
                    },
                    "quantity": 1,
                }
            )
        session = await stripe.checkout.Session.create_async(
            mode="payment",
            line_items=line_items,
            success_url=_order_return_url(
                self.settings.checkout_success_url, order, invoice_token=invoice_token
            ),
            cancel_url=_order_return_url(
                self.settings.checkout_cancel_url, order, invoice_token=invoice_token
            ),
            client_reference_id=order.order_id,
            metadata={
                "order_id": order.order_id,
                "quote_id": order.quote_id,
                "authorization_id": order.authorization_id,
            },
            idempotency_key=f"gaia-checkout-{order.order_id}",
            api_key=api_key,
        )
        if not session.url:
            raise PaymentProviderError("Stripe did not return a hosted checkout URL")
        return CheckoutLink(
            order_id=order.order_id,
            provider="stripe",
            provider_reference=session.id,
            checkout_url=session.url,
        )

    async def get_status(
        self, order: AuthorizedOrder, *, provider_reference: str | None
    ) -> ProviderPaymentStatus:
        secret = self._api_key()
        if not provider_reference:
            raise PaymentProviderError("Stripe checkout reference is not available yet")
        if provider_reference.startswith("pi_"):
            intent = await stripe.PaymentIntent.retrieve_async(provider_reference, api_key=secret)
            if (
                intent.get("livemode") is not False
                or intent.get("metadata", {}).get("order_id") != order.order_id
                or intent.get("metadata", {}).get("authorization_id") != order.authorization_id
            ):
                raise PaymentProviderError("Stripe PaymentIntent does not match the sandbox order")
            status = {
                "succeeded": "paid",
                "canceled": "declined",
                "requires_payment_method": "declined",
            }.get(intent.get("status"), "pending")
            if status == "paid":
                refunds = await stripe.Refund.list_async(
                    payment_intent=provider_reference, limit=100, api_key=secret
                )
                if (
                    sum(
                        int(r.get("amount") or 0)
                        for r in refunds.data
                        if r.get("status") == "succeeded"
                    )
                    >= order.total_minor
                ):
                    status = "refunded"
            return ProviderPaymentStatus(
                order_id=order.order_id,
                provider="stripe",
                provider_reference=provider_reference,
                status=status,
                amount_minor=int(
                    intent.get("amount_received") if status == "paid" else intent.get("amount") or 0
                ),
                currency=str(intent.get("currency", "")).upper(),
            )
        session = await stripe.checkout.Session.retrieve_async(
            provider_reference,
            api_key=secret,
        )
        if session.get("client_reference_id") != order.order_id:
            raise PaymentProviderError("Stripe session does not belong to this order")
        payment_status = session.get("payment_status")
        session_status = session.get("status")
        if payment_status == "paid":
            status = "paid"
            payment_intent = session.get("payment_intent")
            if payment_intent:
                refunds = await stripe.Refund.list_async(
                    payment_intent=payment_intent,
                    limit=100,
                    api_key=secret,
                )
                refunded_amount = sum(
                    int(refund.get("amount") or 0)
                    for refund in refunds.data
                    if refund.get("status") == "succeeded"
                )
                if refunded_amount >= order.total_minor:
                    status = "refunded"
        elif session_status == "expired":
            status = "expired"
        elif session_status == "open":
            status = "pending"
        else:
            status = "pending"
        return ProviderPaymentStatus(
            order_id=order.order_id,
            provider="stripe",
            provider_reference=provider_reference,
            status=status,
            amount_minor=int(session.get("amount_total") or 0),
            currency=str(session.get("currency") or order.currency).upper(),
        )

    async def refund(
        self,
        order: AuthorizedOrder,
        *,
        provider_reference: str | None,
        refund_id: str,
        reason: str,
    ) -> bool:
        if not provider_reference:
            raise PaymentProviderError("Stripe checkout reference is not available for refund")
        if provider_reference.startswith("pi_"):
            await self.get_status(order, provider_reference=provider_reference)
            refund = await stripe.Refund.create_async(
                payment_intent=provider_reference,
                amount=order.total_minor,
                reason="requested_by_customer",
                metadata={"gaia_order_id": order.order_id, "reason": reason[:400]},
                idempotency_key=f"gaia-refund-{refund_id}",
                api_key=self._api_key(),
            )
            return refund.get("status") == "succeeded"
        session = await stripe.checkout.Session.retrieve_async(
            provider_reference,
            api_key=self._api_key(),
        )
        if session.get("client_reference_id") != order.order_id:
            raise PaymentProviderError("Stripe session does not belong to this order")
        payment_intent = session.get("payment_intent")
        if not payment_intent:
            raise PaymentProviderError("Stripe checkout has no payment intent to refund")
        refund = await stripe.Refund.create_async(
            payment_intent=payment_intent,
            reason="requested_by_customer",
            metadata={"gaia_order_id": order.order_id, "reason": reason[:400]},
            idempotency_key=f"gaia-refund-{refund_id}",
            api_key=self._api_key(),
        )
        return refund.get("status") == "succeeded"

    def _api_key(self) -> str:
        if self.settings.stripe_secret_key is None:
            raise PaymentProviderError("Stripe test secret is not configured")
        return self.settings.stripe_secret_key.get_secret_value()


def _invoice_token(settings: PaymentSettings, order: AuthorizedOrder) -> str | None:
    secret = settings.gaia_authorization_secret
    if secret is None:
        return None
    return create_invoice_upload_token(order, secret=secret.get_secret_value())


def _order_return_url(
    url: str,
    order: AuthorizedOrder,
    *,
    invoice_token: str | None = None,
) -> str:
    """Bind provider redirects to the order without changing other URL parameters.

    Keep existing query strings byte-for-byte so provider placeholders such as
    Stripe's ``{CHECKOUT_SESSION_ID}`` remain intact.
    """
    parts = urlsplit(url)
    context = {
        "order_id": order.order_id,
        "provider": order.route,
        "amount_minor": str(order.total_minor),
    }
    if invoice_token:
        context["invoice_token"] = invoice_token
    kept = [
        segment
        for segment in parts.query.split("&")
        if segment and unquote_plus(segment.partition("=")[0]) not in context
    ]
    query = "&".join([*kept, urlencode(context)])
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment))


def _flitt_response_body(response: httpx.Response) -> dict[str, object]:
    response.raise_for_status()
    try:
        payload = response.json()
    except ValueError as exc:
        raise PaymentProviderError("Flitt returned a non-JSON response") from exc
    body = payload.get("response") if isinstance(payload, dict) else None
    if not isinstance(body, dict):
        raise PaymentProviderError("Flitt returned an invalid response envelope")
    return body
