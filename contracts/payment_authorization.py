"""Shared short-lived authorization token contract for VeriGuard and payments."""

import base64
import hashlib
import hmac
import json
import time
from typing import Protocol


class AuthorizedOrderView(Protocol):
    authorization_id: str
    order_id: str
    quote_id: str
    merchant_id: str
    route: str
    total_minor: int
    currency: str

    def model_dump(self, **kwargs: object) -> dict[str, object]: ...


class AuthorizationError(ValueError):
    """A checkout did not arrive with valid, order-bound VeriGuard authority."""


def order_digest(order: AuthorizedOrderView) -> str:
    canonical = json.dumps(
        order.model_dump(exclude={"authorization_id"}),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def create_authorization_token(
    order: AuthorizedOrderView,
    *,
    secret: str,
    issued_at: int | None = None,
    expires_at: int | None = None,
) -> str:
    """Create the HMAC-SHA256 token shared by VeriGuard and payment service."""
    now = issued_at if issued_at is not None else int(time.time())
    expiry = expires_at if expires_at is not None else now + 90
    if expiry <= now or expiry - now > 90:
        raise ValueError("Authorization token lifetime must be between 1 and 90 seconds")
    payload = {
        "authorization_id": order.authorization_id,
        "order_id": order.order_id,
        "quote_id": order.quote_id,
        "merchant_id": order.merchant_id,
        "route": order.route,
        "amount_minor": order.total_minor,
        "currency": order.currency,
        "order_digest": order_digest(order),
        "iat": now,
        "exp": expiry,
    }
    encoded = _encode(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode())
    signature = hmac.new(secret.encode(), encoded.encode(), hashlib.sha256).digest()
    return f"{encoded}.{_encode(signature)}"


def verify_authorization_token(
    token: str,
    order: AuthorizedOrderView,
    *,
    secret: str,
    now: int | None = None,
) -> None:
    try:
        encoded_payload, encoded_signature = token.split(".", maxsplit=1)
        supplied_signature = _decode(encoded_signature)
        payload = json.loads(_decode(encoded_payload))
    except (ValueError, json.JSONDecodeError) as exc:
        raise AuthorizationError("Authorization token is malformed") from exc

    expected_signature = hmac.new(
        secret.encode(), encoded_payload.encode(), hashlib.sha256
    ).digest()
    if not hmac.compare_digest(supplied_signature, expected_signature):
        raise AuthorizationError("Authorization token signature is invalid")

    current_time = int(time.time()) if now is None else now
    if not isinstance(payload, dict):
        raise AuthorizationError("Authorization token payload is invalid")
    if not isinstance(payload.get("iat"), int) or not isinstance(payload.get("exp"), int):
        raise AuthorizationError("Authorization token has invalid timestamps")
    if payload["iat"] > current_time + 30 or payload["exp"] <= current_time:
        raise AuthorizationError("Authorization token is expired or not yet valid")
    if payload["exp"] <= payload["iat"] or payload["exp"] - payload["iat"] > 90:
        raise AuthorizationError("Authorization token lifetime must be between 1 and 90 seconds")

    expected = {
        "authorization_id": order.authorization_id,
        "order_id": order.order_id,
        "quote_id": order.quote_id,
        "merchant_id": order.merchant_id,
        "route": order.route,
        "amount_minor": order.total_minor,
        "currency": order.currency,
        "order_digest": order_digest(order),
    }
    if any(payload.get(key) != value for key, value in expected.items()):
        raise AuthorizationError("Authorization does not match this order and quote")


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)
