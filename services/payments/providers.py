from urllib.parse import urlparse

import httpx
import stripe

from .config import PaymentSettings
from .models import AuthorizedOrder, CheckoutLink
from .signatures import flitt_signature


class PaymentProviderError(RuntimeError):
    """A provider rejected a checkout request or returned an invalid response."""


class FlittProvider:
    def __init__(self, settings: PaymentSettings) -> None:
        self.settings = settings

    async def create_checkout(self, order: AuthorizedOrder) -> CheckoutLink:
        if order.route != "flitt":
            raise ValueError("Order route does not match Flitt adapter")
        order.validate_total()
        parameters: dict[str, object] = {
            "version": "1.0.1",
            "order_id": order.order_id,
            "merchant_id": self.settings.flitt_merchant_id,
            "order_desc": f"GAIA tech shop order {order.order_id}",
            "amount": order.total_minor,
            "currency": order.currency,
            "response_url": self.settings.checkout_success_url,
            "merchant_data": order.authorization_id,
        }
        parameters["signature"] = flitt_signature(
            parameters, self.settings.flitt_secret_key.get_secret_value()
        )
        endpoint = self.settings.flitt_api_base_url.rstrip("/") + "/api/checkout/url"
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(endpoint, json={"request": parameters})
        response.raise_for_status()
        body = response.json().get("response", {})
        checkout_url = body.get("checkout_url")
        parsed = urlparse(checkout_url or "")
        if body.get("response_status") != "success" or parsed.scheme != "https":
            raise PaymentProviderError("Flitt did not return a valid hosted checkout URL")
        return CheckoutLink(
            order_id=order.order_id,
            provider="flitt",
            provider_reference=order.order_id,
            checkout_url=checkout_url,
        )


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
        stripe.api_key = secret.get_secret_value()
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
            success_url=self.settings.checkout_success_url,
            cancel_url=self.settings.checkout_cancel_url,
            client_reference_id=order.order_id,
            metadata={
                "order_id": order.order_id,
                "quote_id": order.quote_id,
                "authorization_id": order.authorization_id,
            },
            idempotency_key=f"gaia-checkout-{order.order_id}",
        )
        if not session.url:
            raise PaymentProviderError("Stripe did not return a hosted checkout URL")
        return CheckoutLink(
            order_id=order.order_id,
            provider="stripe",
            provider_reference=session.id,
            checkout_url=session.url,
        )
