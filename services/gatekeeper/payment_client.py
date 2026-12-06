"""Client for Rohan's payment service. Only VeriGuard calls it, after consuming authority."""

from typing import Any, Protocol

import httpx

from services.payments.models import AuthorizedOrder

CHECKOUT_FIELDS = ("provider", "provider_reference", "checkout_url")


class PaymentRejected(Exception):
    """The payment service definitely refused the checkout. No payment can follow."""


class PaymentUncertain(Exception):
    """The outcome is unknown. Keep the reservation and reconcile later."""


class PaymentClient(Protocol):
    def create_checkout(self, order: AuthorizedOrder, token: str) -> dict[str, Any]: ...

    def get_order(self, order_id: str) -> dict[str, Any] | None: ...


class HttpPaymentClient:
    def __init__(self, base_url: str, *, timeout: float = 15.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def create_checkout(self, order: AuthorizedOrder, token: str) -> dict[str, Any]:
        body = {"order": order.model_dump(mode="json"), "authorization_token": token}
        try:
            response = httpx.post(f"{self.base_url}/v1/checkouts", json=body, timeout=self.timeout)
        except httpx.HTTPError as exc:
            raise PaymentUncertain(f"Payment service unreachable: {exc}") from exc
        if response.status_code == 200:
            try:
                link = response.json()
            except ValueError as exc:
                raise PaymentUncertain("Payment service returned a non-JSON response") from exc
            if not isinstance(link, dict) or not all(
                isinstance(link.get(k), str) for k in CHECKOUT_FIELDS
            ):
                raise PaymentUncertain("Payment service returned an incomplete checkout link")
            return link
        detail = _detail(response)
        if response.status_code in {403, 422}:
            raise PaymentRejected(detail)
        raise PaymentUncertain(detail)

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        try:
            response = httpx.get(f"{self.base_url}/v1/orders/{order_id}", timeout=self.timeout)
        except httpx.HTTPError as exc:
            raise PaymentUncertain(f"Payment service unreachable: {exc}") from exc
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise PaymentUncertain(_detail(response))
        return response.json()


def _detail(response: httpx.Response) -> str:
    try:
        return str(response.json().get("detail", response.text))
    except ValueError:
        return f"HTTP {response.status_code}: {response.text[:200]}"
