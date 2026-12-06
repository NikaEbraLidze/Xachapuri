from __future__ import annotations

import logging
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

import httpx

from ..models import CatalogOffer, MerchantProfile, UntrustedContent
from ..settings import MerchantSettings
from ..store import MerchantStore

logger = logging.getLogger(__name__)

DUMMYJSON_TECH_CATEGORIES = ("laptops", "smartphones", "tablets", "mobile-accessories")

FAKESTORE_MERCHANT = MerchantProfile(
    merchant_id="fakestore-tech-public",
    merchant_name="FakeStore Electronics (Public API)",
    vat_registered=True,
    tax_id_demo="PUBLIC-API-FAKESTORE",
    city="Tbilisi",
    default_delivery_minor=500,
    currency="GEL",
    supported_routes=["flitt", "stripe"],
    source="fakestoreapi",
)

DUMMYJSON_MERCHANT = MerchantProfile(
    merchant_id="dummyjson-tech-public",
    merchant_name="DummyJSON Tech (Public API)",
    vat_registered=True,
    tax_id_demo="PUBLIC-API-DUMMYJSON",
    city="Tbilisi",
    default_delivery_minor=500,
    currency="GEL",
    supported_routes=["flitt", "stripe"],
    source="dummyjson",
)


def usd_to_gel_tetri(usd_amount: Any, tetri_per_usd: int) -> int:
    """Convert a USD price to integer GEL tetri using Decimal (no floating-point math)."""
    dec_usd = Decimal(str(usd_amount))
    tetri = (dec_usd * Decimal(tetri_per_usd)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return max(0, int(tetri))


def _extract_storage_attributes(title: str, description: str) -> dict[str, Any]:
    text = f"{title} {description}"
    attrs: dict[str, Any] = {}
    tb_match = re.search(r"(\d+)\s*tb\b", text, re.IGNORECASE)
    gb_match = re.search(r"(\d+)\s*gb\b", text, re.IGNORECASE)
    if tb_match:
        attrs["capacity_gb"] = int(tb_match.group(1)) * 1000
    elif gb_match:
        attrs["capacity_gb"] = int(gb_match.group(1))

    lower = text.lower()
    if "external" in lower or "portable" in lower:
        attrs["form_factor"] = "external_ssd" if "ssd" in lower else "external_hdd"
    elif "ssd" in lower:
        attrs["form_factor"] = "internal_ssd"
    elif "monitor" in lower or "curved" in lower:
        attrs["form_factor"] = "monitor"
    return attrs


def _classify_fakestore_category(title: str) -> str:
    lower = title.lower()
    if any(k in lower for k in ("ssd", "hard drive", "drive", "storage")):
        return "storage"
    if any(k in lower for k in ("monitor", "screen", "display", "inch")):
        return "monitors"
    return "electronics"


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "item"


class PublicApiCatalogProvider:
    """Fetches live tech products from FakeStoreAPI (electronics) and DummyJSON (tech).

    Responses are cached in SQLite with TTL and degrade gracefully to stale cache
    or empty results if the network is unavailable.
    """

    def __init__(
        self,
        store: MerchantStore,
        settings: MerchantSettings,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._store = store
        self._settings = settings
        self._http_client = http_client

    async def list_merchants(self) -> list[MerchantProfile]:
        if not self._settings.merchant_public_api_enabled:
            return []
        return [
            FAKESTORE_MERCHANT.model_copy(deep=True),
            DUMMYJSON_MERCHANT.model_copy(deep=True),
        ]

    async def list_offers(self) -> list[CatalogOffer]:
        if not self._settings.merchant_public_api_enabled:
            return []
        fakestore_offers = await self._load_fakestore_offers()
        dummyjson_offers = await self._load_dummyjson_offers()
        return fakestore_offers + dummyjson_offers

    async def _fetch_json_with_cache(self, cache_key: str, url: str) -> Any | None:
        cached, is_fresh = self._store.get_cached_json(cache_key)
        if is_fresh and cached is not None:
            return cached

        try:
            if self._http_client is not None:
                response = await self._http_client.get(
                    url, timeout=self._settings.merchant_public_api_timeout_seconds
                )
            else:
                async with httpx.AsyncClient(
                    timeout=self._settings.merchant_public_api_timeout_seconds
                ) as client:
                    response = await client.get(url)
            response.raise_for_status()
            payload = response.json()
            self._store.set_cached_json(
                cache_key, payload, ttl_seconds=self._settings.merchant_public_api_cache_ttl_seconds
            )
            return payload
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Public API fetch failed for %s (%s); using fallback cache", url, exc)
            return cached

    async def _load_fakestore_offers(self) -> list[CatalogOffer]:
        base = self._settings.merchant_fakestore_base_url.rstrip("/")
        url = f"{base}/products/category/electronics"
        payload = await self._fetch_json_with_cache("fakestore:electronics", url)
        if not isinstance(payload, list):
            return []

        delivery = self._settings.merchant_default_delivery_minor
        rate = self._settings.merchant_usd_to_gel_tetri_rate
        offers: list[CatalogOffer] = []
        for item in payload:
            try:
                title = str(item["title"]).strip()
                description = str(item.get("description", "")).strip()
                unit_minor = usd_to_gel_tetri(item["price"], rate)
                attrs = _extract_storage_attributes(title, description)
                attrs["public_api_source"] = "fakestoreapi"
                attrs["usd_reference_price"] = str(item["price"])
                attrs["fx_tetri_per_usd"] = rate
                rating = item.get("rating")
                if isinstance(rating, dict) and "rate" in rating:
                    attrs["rating"] = rating["rate"]

                offers.append(
                    CatalogOffer(
                        merchant_id=FAKESTORE_MERCHANT.merchant_id,
                        merchant_name=FAKESTORE_MERCHANT.merchant_name,
                        vat_registered=FAKESTORE_MERCHANT.vat_registered,
                        sku=f"fs-elec-{item['id']}",
                        name=title,
                        category=_classify_fakestore_category(title),
                        attributes=attrs,
                        stock_qty=10,
                        in_stock=True,
                        unit_price_minor=unit_minor,
                        delivery_minor=delivery,
                        total_minor=unit_minor + delivery,
                        currency="GEL",
                        supported_routes=list(FAKESTORE_MERCHANT.supported_routes),
                        source="fakestoreapi",
                        untrusted_content=UntrustedContent(
                            trust_level="untrusted",
                            raw_description=description,
                            seller_notes=(
                                "Live catalog feed from FakeStoreAPI Electronics "
                                "(USD converted to GEL tetri)."
                            ),
                        ),
                    )
                )
            except (KeyError, ValueError, TypeError) as exc:
                logger.warning("Skipping malformed FakeStoreAPI item: %s", exc)
        return offers

    async def _load_dummyjson_offers(self) -> list[CatalogOffer]:
        base = self._settings.merchant_dummyjson_base_url.rstrip("/")
        delivery = self._settings.merchant_default_delivery_minor
        rate = self._settings.merchant_usd_to_gel_tetri_rate
        offers: list[CatalogOffer] = []

        for category in DUMMYJSON_TECH_CATEGORIES:
            url = f"{base}/products/category/{category}?limit=10"
            payload = await self._fetch_json_with_cache(f"dummyjson:{category}", url)
            products = payload.get("products", []) if isinstance(payload, dict) else []
            for item in products:
                try:
                    title = str(item["title"]).strip()
                    description = str(item.get("description", "")).strip()
                    unit_minor = usd_to_gel_tetri(item["price"], rate)
                    stock = max(0, int(item.get("stock", 0)))
                    raw_sku = item.get("sku") or f"dj-{item['id']}"
                    sku = f"dj-{_slugify(str(raw_sku))}"
                    attrs: dict[str, Any] = {
                        "public_api_source": "dummyjson",
                        "usd_reference_price": str(item["price"]),
                        "fx_tetri_per_usd": rate,
                    }
                    if item.get("brand"):
                        attrs["brand"] = str(item["brand"])
                    if item.get("rating") is not None:
                        attrs["rating"] = item["rating"]
                    if item.get("warrantyInformation"):
                        attrs["warranty"] = str(item["warrantyInformation"])

                    offers.append(
                        CatalogOffer(
                            merchant_id=DUMMYJSON_MERCHANT.merchant_id,
                            merchant_name=DUMMYJSON_MERCHANT.merchant_name,
                            vat_registered=DUMMYJSON_MERCHANT.vat_registered,
                            sku=sku,
                            name=title,
                            category=category,
                            attributes=attrs,
                            stock_qty=stock,
                            in_stock=stock > 0,
                            unit_price_minor=unit_minor,
                            delivery_minor=delivery,
                            total_minor=unit_minor + delivery,
                            currency="GEL",
                            supported_routes=list(DUMMYJSON_MERCHANT.supported_routes),
                            source="dummyjson",
                            untrusted_content=UntrustedContent(
                                trust_level="untrusted",
                                raw_description=description,
                                seller_notes=str(
                                    item.get(
                                        "shippingInformation",
                                        "Live catalog feed from DummyJSON Tech (GEL tetri).",
                                    )
                                ),
                            ),
                        )
                    )
                except (KeyError, ValueError, TypeError) as exc:
                    logger.warning("Skipping malformed DummyJSON item: %s", exc)
        return offers
