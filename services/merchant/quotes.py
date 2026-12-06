from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime, timedelta, timezone
from uuid import uuid4

from .catalog.composite import CompositeCatalogProvider
from .models import (
    Quote,
    QuoteItem,
    QuoteRefreshResult,
    QuoteRequestItem,
    is_known_delivery_city,
)
from .settings import MerchantSettings
from .store import MerchantStore


def compute_quote_digest(
    *,
    merchant_id: str,
    seller_tax_id: str | None = None,
    seller_vat_registered: bool | None = None,
    currency: str,
    items: list[QuoteItem],
    delivery_minor: int,
    total_minor: int,
    quote_expires_at: datetime,
    delivery_date: date | None = None,
) -> str:
    """Compute a deterministic SHA-256 digest binding the exact quote terms."""
    canonical = {
        "merchant_id": merchant_id,
        "seller_tax_id": seller_tax_id,
        "seller_vat_registered": seller_vat_registered,
        "currency": currency,
        "items": [item.model_dump() for item in items],
        "delivery_minor": delivery_minor,
        "total_minor": total_minor,
        "quote_expires_at": quote_expires_at.astimezone(UTC).isoformat(),
    }
    if delivery_date is not None:
        canonical["delivery_date"] = delivery_date.isoformat()
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def with_expiry(quote: Quote, *, status: str, quote_expires_at: datetime) -> Quote:
    """Copy a quote with a new status/expiry and a digest recomputed over the new terms."""
    digest = compute_quote_digest(
        merchant_id=quote.merchant_id,
        seller_tax_id=quote.seller_tax_id,
        seller_vat_registered=quote.seller_vat_registered,
        currency=quote.currency,
        items=quote.items,
        delivery_minor=quote.delivery_minor,
        total_minor=quote.total_minor,
        quote_expires_at=quote_expires_at,
        delivery_date=quote.delivery_date,
    )
    return quote.model_copy(
        update={"status": status, "quote_expires_at": quote_expires_at, "quote_digest": digest}
    )


def merge_quote_items(items: list[QuoteRequestItem]) -> list[QuoteRequestItem]:
    """Combine repeated SKUs so stock is checked against the total requested quantity."""
    totals: dict[str, int] = {}
    for item in items:
        totals[item.sku] = totals.get(item.sku, 0) + item.quantity
    return [QuoteRequestItem(sku=sku, quantity=qty) for sku, qty in totals.items()]


class QuoteEngine:
    """Creates, persists, and re-validates time-bound merchant quotes in integer tetri."""

    def __init__(
        self,
        catalog: CompositeCatalogProvider,
        store: MerchantStore,
        settings: MerchantSettings,
    ) -> None:
        self._catalog = catalog
        self._store = store
        self._settings = settings

    async def create_quote(
        self,
        merchant_id: str,
        items: list[QuoteRequestItem],
        delivery_city: str = "Tbilisi",
        now: datetime | None = None,
        exclude_quote_id: str | None = None,
    ) -> Quote:
        if not items:
            raise ValueError("At least one item is required to create a quote.")
        items = merge_quote_items(items)
        if not is_known_delivery_city(delivery_city):
            raise ValueError(f"Delivery is not available to '{delivery_city}'.")
        current = (now or datetime.now(UTC)).astimezone(UTC)

        merchant = await self._catalog.get_merchant_profile(merchant_id)
        if merchant is None:
            raise ValueError(f"Unknown merchant_id: {merchant_id}")

        quote_items: list[QuoteItem] = []
        delivery_minor: int | None = None
        delivery_date = None

        for req in items:
            offer = await self._catalog.get_offer(
                merchant_id=merchant_id,
                sku=req.sku,
                delivery_city=delivery_city,
            )
            if offer is None:
                raise ValueError(f"SKU '{req.sku}' not found for merchant '{merchant_id}'.")
            available = offer.stock_qty - self._store.reserved_quantity(
                merchant_id, offer.sku, current, exclude_quote_id=exclude_quote_id
            )
            if not offer.in_stock or available < req.quantity:
                raise ValueError(
                    f"Insufficient stock for SKU '{req.sku}': "
                    f"requested {req.quantity}, available {max(available, 0)}."
                )
            quote_items.append(
                QuoteItem(
                    sku=offer.sku,
                    name=offer.name,
                    quantity=req.quantity,
                    unit_price_minor=offer.unit_price_minor,
                )
            )
            delivery_minor = offer.delivery_minor
            days = offer.attributes.get("delivery_days")
            if type(days) is int and days >= 0:
                promise = current.astimezone(timezone(timedelta(hours=4))).date() + timedelta(
                    days=days
                )
                delivery_date = max(delivery_date, promise) if delivery_date else promise

        assert delivery_minor is not None
        subtotal_minor = sum(item.quantity * item.unit_price_minor for item in quote_items)
        total_minor = subtotal_minor + delivery_minor

        state = self._store.get_scenario_state()
        if state.force_expire_quotes:
            expires_at = current - timedelta(seconds=60)
            status = "expired"
        else:
            expires_at = current + timedelta(seconds=self._settings.merchant_quote_ttl_seconds)
            status = "valid"

        digest = compute_quote_digest(
            merchant_id=merchant_id,
            seller_tax_id=merchant.tax_id_demo,
            seller_vat_registered=merchant.vat_registered,
            currency="GEL",
            items=quote_items,
            delivery_minor=delivery_minor,
            total_minor=total_minor,
            quote_expires_at=expires_at,
            delivery_date=delivery_date,
        )

        quote = Quote(
            delivery_date=delivery_date,
            quote_id=f"quote-{uuid4().hex[:12]}",
            quote_digest=digest,
            merchant_id=merchant_id,
            seller_tax_id=merchant.tax_id_demo,
            seller_vat_registered=merchant.vat_registered,
            currency="GEL",
            items=quote_items,
            subtotal_minor=subtotal_minor,
            delivery_minor=delivery_minor,
            total_minor=total_minor,
            delivery_city=delivery_city,
            supported_routes=list(merchant.supported_routes),
            status=status,
            created_at=current,
            quote_expires_at=expires_at,
        )
        self._store.save_quote(quote)
        return quote

    async def refresh_quote(
        self,
        quote_id: str,
        now: datetime | None = None,
    ) -> QuoteRefreshResult:
        existing = self._store.get_quote(quote_id)
        if existing is None:
            raise KeyError(f"Quote not found: {quote_id}")

        current = (now or datetime.now(UTC)).astimezone(UTC)
        state = self._store.get_scenario_state()

        # A quote replaced by a revised one (status price_changed) must never become payable
        # again, even if prices later return to the original terms.
        superseded = existing.status == "price_changed"
        if (
            superseded
            or state.force_expire_quotes
            or existing.quote_expires_at.astimezone(UTC) <= current
        ):
            expires_at = existing.quote_expires_at.astimezone(UTC)
            if expires_at > current:
                expires_at = current - timedelta(seconds=1)
            expired = with_expiry(existing, status="expired", quote_expires_at=expires_at)
            self._store.save_quote(expired)
            return QuoteRefreshResult(
                original_quote_id=existing.quote_id,
                status="expired",
                reasons=["quote_superseded"] if superseded else ["quote_expired"],
                previous_total_minor=existing.total_minor,
                current_total_minor=None,
                price_delta_minor=None,
                quote=expired,
            )

        recomputed_items: list[QuoteItem] = []
        current_delivery_minor: int | None = None
        current_delivery_date = None
        for item in existing.items:
            offer = await self._catalog.get_offer(
                merchant_id=existing.merchant_id,
                sku=item.sku,
                delivery_city=existing.delivery_city,
            )
            held = self._store.reserved_quantity(
                existing.merchant_id, item.sku, current, exclude_quote_id=existing.quote_id
            )
            if offer is None or not offer.in_stock or offer.stock_qty - held < item.quantity:
                oos = existing.model_copy(update={"status": "out_of_stock"})
                self._store.save_quote(oos)
                return QuoteRefreshResult(
                    original_quote_id=existing.quote_id,
                    status="out_of_stock",
                    reasons=["item_out_of_stock"],
                    previous_total_minor=existing.total_minor,
                    current_total_minor=None,
                    price_delta_minor=None,
                    quote=oos,
                )
            recomputed_items.append(
                QuoteItem(
                    sku=offer.sku,
                    name=offer.name,
                    quantity=item.quantity,
                    unit_price_minor=offer.unit_price_minor,
                )
            )
            current_delivery_minor = offer.delivery_minor
            days = offer.attributes.get("delivery_days")
            if type(days) is int and days >= 0:
                promise = current.astimezone(timezone(timedelta(hours=4))).date() + timedelta(
                    days=days
                )
                current_delivery_date = (
                    max(current_delivery_date, promise) if current_delivery_date else promise
                )

        assert current_delivery_minor is not None
        current_subtotal = sum(i.quantity * i.unit_price_minor for i in recomputed_items)

        reasons: list[str] = []
        if current_delivery_date != existing.delivery_date:
            reasons.append("delivery_date_changed")
        if current_delivery_minor != existing.delivery_minor:
            reasons.append("delivery_fee_changed")
        if current_subtotal != existing.subtotal_minor:
            reasons.append("item_price_changed")

        if reasons:
            self._store.update_quote_status(existing.quote_id, "price_changed")
            revised = await self.create_quote(
                merchant_id=existing.merchant_id,
                items=[
                    QuoteRequestItem(sku=item.sku, quantity=item.quantity)
                    for item in existing.items
                ],
                delivery_city=existing.delivery_city,
                now=current,
                exclude_quote_id=existing.quote_id,
            )
            return QuoteRefreshResult(
                original_quote_id=existing.quote_id,
                status="price_changed",
                reasons=reasons,
                previous_total_minor=existing.total_minor,
                current_total_minor=revised.total_minor,
                price_delta_minor=revised.total_minor - existing.total_minor,
                quote=revised,
            )

        if existing.status != "valid":
            # e.g. stock came back after an out_of_stock refresh
            existing = existing.model_copy(update={"status": "valid"})
            self._store.save_quote(existing)
        return QuoteRefreshResult(
            original_quote_id=existing.quote_id,
            status="valid",
            reasons=[],
            previous_total_minor=existing.total_minor,
            current_total_minor=existing.total_minor,
            price_delta_minor=0,
            quote=existing,
        )
