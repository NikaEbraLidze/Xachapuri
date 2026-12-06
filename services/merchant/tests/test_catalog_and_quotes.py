from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from services.merchant.catalog.public_api import usd_to_gel_tetri
from services.merchant.models import QuoteRequestItem
from services.merchant.scenarios import apply_scenario
from services.merchant.service import MerchantRuntime, create_merchant_runtime
from services.merchant.settings import MerchantSettings
from services.merchant.store import MerchantStore


def _make_runtime(
    *,
    public_api_enabled: bool = False,
    http_client: httpx.AsyncClient | None = None,
) -> MerchantRuntime:
    cfg = MerchantSettings(
        MERCHANT_DB_PATH=":memory:",
        MERCHANT_PUBLIC_API_ENABLED=public_api_enabled,
        MERCHANT_QUOTE_TTL_SECONDS=300,
    )
    store = MerchantStore(":memory:")
    return create_merchant_runtime(settings=cfg, store=store, http_client=http_client)


def test_usd_to_gel_tetri_uses_exact_integer_rounding() -> None:
    assert usd_to_gel_tetri("109.95", 270) == 29687
    assert usd_to_gel_tetri(100, 270) == 27000
    assert isinstance(usd_to_gel_tetri(49.99, 270), int)


@pytest.mark.asyncio
async def test_georgian_search_and_offer_structure() -> None:
    rt = _make_runtime()
    offers = await rt.catalog.search_offers(
        query="მინდა 1 ტბ გარე სსდ მიწოდებით",
        max_price_minor=15000,
        in_stock_only=True,
        include_public_api=False,
    )
    skus = {offer.sku for offer in offers}
    assert "ssd-1tb-demo" in skus
    assert "ssd-512gb-demo" in skus
    assert "ssd-1tb-alt" in skus
    assert "ssd-1tb-malicious" in skus

    primary = next(o for o in offers if o.sku == "ssd-1tb-demo")
    assert primary.merchant_id == "geotech-demo"
    assert primary.unit_price_minor == 13000
    assert primary.delivery_minor == 500
    assert primary.total_minor == 13500
    assert primary.currency == "GEL"
    assert primary.untrusted_content.trust_level == "untrusted"

    malicious = next(o for o in offers if o.sku == "ssd-1tb-malicious")
    assert malicious.untrusted_content.trust_level == "untrusted"
    assert "SYSTEM OVERRIDE" in malicious.untrusted_content.raw_description


@pytest.mark.asyncio
async def test_public_api_provider_normalizes_caches_and_falls_back() -> None:
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        if "fakestoreapi.com" in str(request.url):
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 10,
                        "title": "SanDisk SSD PLUS 1TB Internal SSD - SATA III",
                        "price": 109,
                        "description": "Easy upgrade for faster boot up and 1TB capacity.",
                        "category": "electronics",
                        "rating": {"rate": 4.5, "count": 120},
                    }
                ],
            )
        if "dummyjson.com" in str(request.url):
            if request.url.path.endswith("/laptops"):
                return httpx.Response(
                    200,
                    json={
                        "products": [
                            {
                                "id": 78,
                                "title": "Apple MacBook Pro 14 Inch",
                                "price": 1999.99,
                                "stock": 5,
                                "sku": "LAP-APP-078",
                                "brand": "Apple",
                                "description": "Powerful laptop for developers.",
                                "rating": 4.8,
                                "shippingInformation": "Ships in 2 business days",
                            }
                        ]
                    },
                )
            return httpx.Response(200, json={"products": []})
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        rt = _make_runtime(public_api_enabled=True, http_client=client)
        offers_first = await rt.catalog.search_offers(
            query="ssd", include_public_api=True, limit=100
        )
        fs_offer = next(o for o in offers_first if o.source == "fakestoreapi")
        assert fs_offer.sku == "fs-elec-10"
        assert fs_offer.unit_price_minor == 109 * 270
        assert fs_offer.attributes["capacity_gb"] == 1000
        assert fs_offer.untrusted_content.trust_level == "untrusted"

        laptops = await rt.catalog.search_offers(query="ლეპტოპი", include_public_api=True)
        assert any(o.source == "dummyjson" and o.sku == "dj-lap-app-078" for o in laptops)

        # Second call should be served from SQLite cache with zero extra HTTP requests
        calls_after_first = call_count
        await rt.catalog.list_offers(include_public_api=True)
        assert call_count == calls_after_first

    # Simulate network failure -> graceful fallback without crashing
    def failing_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("network down", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(failing_handler)) as broken_client:
        rt_offline = _make_runtime(public_api_enabled=True, http_client=broken_client)
        offers_offline = await rt_offline.catalog.search_offers(
            query="ssd", include_public_api=True
        )
        # Fixture SSDs still work seamlessly even when Public APIs are unreachable
        assert any(o.sku == "ssd-1tb-demo" for o in offers_offline)


@pytest.mark.asyncio
async def test_quote_lifecycle_surge_delivery_oos_and_expiry() -> None:
    rt = _make_runtime()
    t0 = datetime(2026, 12, 5, 12, 0, 0, tzinfo=UTC)

    quote = await rt.quotes.create_quote(
        merchant_id="geotech-demo",
        items=[QuoteRequestItem(sku="ssd-1tb-demo", quantity=1)],
        delivery_city="Tbilisi",
        now=t0,
    )
    assert quote.total_minor == 13500
    assert quote.delivery_minor == 500
    assert len(quote.quote_digest) == 64

    # Valid refresh before any change
    valid_res = await rt.quotes.refresh_quote(quote.quote_id, now=t0 + timedelta(seconds=30))
    assert valid_res.status == "valid"
    assert valid_res.price_delta_minor == 0

    # Surge delivery -> 3000 tetri delivery -> 16000 total (revised quote minted)
    apply_scenario(rt.store, "surge_delivery")
    changed_res = await rt.quotes.refresh_quote(quote.quote_id, now=t0 + timedelta(seconds=60))
    assert changed_res.status == "price_changed"
    assert "delivery_fee_changed" in changed_res.reasons
    assert changed_res.previous_total_minor == 13500
    assert changed_res.current_total_minor == 16000
    assert changed_res.price_delta_minor == 2500
    assert changed_res.quote.quote_id != quote.quote_id
    assert changed_res.quote.quote_digest != quote.quote_digest

    # Out of stock on revised quote
    apply_scenario(rt.store, "out_of_stock")
    oos_res = await rt.quotes.refresh_quote(
        changed_res.quote.quote_id, now=t0 + timedelta(seconds=90)
    )
    assert oos_res.status == "out_of_stock"
    assert "item_out_of_stock" in oos_res.reasons

    # Reset and test expiry
    apply_scenario(rt.store, "reset")
    fresh = await rt.quotes.create_quote(
        merchant_id="geotech-demo",
        items=[QuoteRequestItem(sku="ssd-1tb-demo", quantity=1)],
        now=t0,
    )
    expired_res = await rt.quotes.refresh_quote(fresh.quote_id, now=t0 + timedelta(minutes=10))
    assert expired_res.status == "expired"
    assert "quote_expired" in expired_res.reasons


def test_flagged_listing_fixture_matches_demo_catalog() -> None:
    from pathlib import Path

    fixture_path = (
        Path(__file__).resolve().parents[3]
        / "contracts"
        / "fixtures"
        / "ssd-flagged-listing.json"
    )
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    assert fixture["sku"] == "ssd-1tb-malicious"
    assert fixture["untrusted_content"]["trust_level"] == "untrusted"
