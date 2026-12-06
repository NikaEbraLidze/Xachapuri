"""Regression tests for merchant quote integrity and admin protection."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from services.merchant.main import create_app
from services.merchant.models import QuoteRequestItem
from services.merchant.quotes import compute_quote_digest
from services.merchant.scenarios import apply_scenario
from services.merchant.service import MerchantRuntime, create_merchant_runtime
from services.merchant.settings import MerchantSettings
from services.merchant.store import MerchantStore

ITEM = [QuoteRequestItem(sku="ssd-1tb-demo", quantity=1)]


def _runtime(**overrides: object) -> MerchantRuntime:
    cfg = MerchantSettings(
        MERCHANT_DB_PATH=":memory:", MERCHANT_PUBLIC_API_ENABLED=False, **overrides
    )
    return create_merchant_runtime(settings=cfg, store=MerchantStore(":memory:"))


def _digest_ok(quote: object) -> bool:
    return (
        compute_quote_digest(
            merchant_id=quote.merchant_id,  # type: ignore[attr-defined]
            seller_tax_id=quote.seller_tax_id,  # type: ignore[attr-defined]
            seller_vat_registered=quote.seller_vat_registered,  # type: ignore[attr-defined]
            currency=quote.currency,  # type: ignore[attr-defined]
            items=quote.items,  # type: ignore[attr-defined]
            delivery_minor=quote.delivery_minor,  # type: ignore[attr-defined]
            total_minor=quote.total_minor,  # type: ignore[attr-defined]
            quote_expires_at=quote.quote_expires_at,  # type: ignore[attr-defined]
            delivery_date=quote.delivery_date,  # type: ignore[attr-defined]
        )
        == quote.quote_digest
    )  # type: ignore[attr-defined]


@pytest.mark.asyncio
async def test_duplicate_line_items_are_merged_and_stock_checked() -> None:
    rt = _runtime()
    with pytest.raises(ValueError, match="Insufficient stock"):
        await rt.quotes.create_quote(
            "geotech-demo",
            [QuoteRequestItem(sku="ssd-1tb-demo", quantity=12)] * 2,
        )
    quote = await rt.quotes.create_quote(
        "geotech-demo", [QuoteRequestItem(sku="ssd-1tb-demo", quantity=2)] * 2
    )
    assert len(quote.items) == 1 and quote.items[0].quantity == 4


@pytest.mark.asyncio
async def test_forced_expiry_keeps_digest_consistent() -> None:
    rt = _runtime()
    quote = await rt.quotes.create_quote("geotech-demo", ITEM)
    apply_scenario(rt.store, "expire_quotes")
    result = await rt.quotes.refresh_quote(quote.quote_id)
    assert result.status == "expired"
    assert result.quote.quote_expires_at <= datetime.now(UTC)
    assert _digest_ok(result.quote)


@pytest.mark.asyncio
async def test_superseded_quote_cannot_be_revived() -> None:
    rt = _runtime()
    original = await rt.quotes.create_quote("geotech-demo", ITEM)
    apply_scenario(rt.store, "surge_delivery")
    changed = await rt.quotes.refresh_quote(original.quote_id)
    assert changed.status == "price_changed"
    apply_scenario(rt.store, "reset")
    again = await rt.quotes.refresh_quote(original.quote_id)
    assert again.status == "expired"
    assert again.reasons == ["quote_superseded"]
    assert _digest_ok(again.quote)


@pytest.mark.asyncio
async def test_out_of_stock_quote_returns_to_valid_when_restocked() -> None:
    rt = _runtime()
    quote = await rt.quotes.create_quote("geotech-demo", ITEM)
    apply_scenario(rt.store, "out_of_stock")
    assert (await rt.quotes.refresh_quote(quote.quote_id)).status == "out_of_stock"
    apply_scenario(rt.store, "reset")
    restocked = await rt.quotes.refresh_quote(quote.quote_id)
    assert restocked.status == "valid" and restocked.quote.status == "valid"


def test_admin_scenarios_require_token_when_configured() -> None:
    app = create_app(_runtime(MERCHANT_ADMIN_TOKEN="s3cret"))
    with TestClient(app) as client:
        assert client.post("/admin/scenarios/surge_delivery").status_code == 401
        wrong = client.post("/admin/scenarios/reset", headers={"X-Admin-Token": "nope"})
        assert wrong.status_code == 401
        ok = client.post("/admin/scenarios/reset", headers={"X-Admin-Token": "s3cret"})
        assert ok.status_code == 200
        assert client.get("/admin/scenarios").status_code == 401


def test_admin_scenarios_are_disabled_when_token_is_unset() -> None:
    with TestClient(create_app(_runtime())) as client:
        assert client.post("/admin/scenarios/reset").status_code == 503
        assert client.get("/admin/scenarios").status_code == 503


@pytest.mark.asyncio
async def test_live_quotes_reserve_stock() -> None:
    rt = _runtime()
    await rt.quotes.create_quote(
        "geotech-demo", [QuoteRequestItem(sku="ssd-1tb-demo", quantity=12)]
    )
    with pytest.raises(ValueError, match="Insufficient stock"):
        await rt.quotes.create_quote("geotech-demo", ITEM)


@pytest.mark.asyncio
async def test_refresh_does_not_count_its_own_reservation() -> None:
    rt = _runtime()
    quote = await rt.quotes.create_quote(
        "geotech-demo", [QuoteRequestItem(sku="ssd-1tb-demo", quantity=12)]
    )
    assert (await rt.quotes.refresh_quote(quote.quote_id)).status == "valid"


@pytest.mark.asyncio
async def test_unknown_delivery_city_is_rejected() -> None:
    rt = _runtime()
    with pytest.raises(ValueError, match="Delivery is not available"):
        await rt.quotes.create_quote("geotech-demo", ITEM, delivery_city="Mars")
    assert (await rt.quotes.create_quote("geotech-demo", ITEM, delivery_city="ბათუმი")).quote_id


def test_quantity_must_be_a_real_integer() -> None:
    with pytest.raises(ValueError):
        QuoteRequestItem.model_validate({"sku": "ssd-1tb-demo", "quantity": "2"})


def test_single_character_query_tokens_are_ignored() -> None:
    from services.merchant.catalog.composite import _tokenize

    assert _tokenize("1 TB SSD") == ["tb", "ssd"]
