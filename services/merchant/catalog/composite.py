from __future__ import annotations

import re

from ..models import CatalogOffer, MerchantProfile, ScenarioState
from ..settings import MerchantSettings
from ..store import MerchantStore
from .fixtures import GeorgianDemoFixtureProvider
from .public_api import PublicApiCatalogProvider

# Georgian-to-English tech synonym expansion for catalog search
GEORGIAN_SYNONYMS: dict[str, tuple[str, ...]] = {
    "გარე": ("external", "portable"),
    "პორტატული": ("external", "portable"),
    "სსდ": ("ssd", "storage"),
    "დისკი": ("ssd", "drive", "storage"),
    "მყარი": ("drive", "ssd", "storage"),
    "ტბ": ("tb", "1000"),
    "ტერაბაიტი": ("tb", "1000"),
    "გბ": ("gb",),
    "გიგაბაიტი": ("gb",),
    "ლეპტოპი": ("laptop", "laptops"),
    "ნოუთბუქი": ("laptop", "laptops"),
    "ტელეფონი": ("smartphone", "smartphones", "phone"),
    "სმარტფონი": ("smartphone", "smartphones"),
    "პლანშეტი": ("tablet", "tablets"),
    "მონიტორი": ("monitor", "monitors"),
    "მაუსი": ("mouse", "accessories"),
    "ჰაბი": ("hub", "usb-c", "accessories"),
    "აქსესუარი": ("accessories", "mobile-accessories"),
    "აქსესუარები": ("accessories", "mobile-accessories"),
    "ტექნიკა": ("storage", "laptops", "smartphones", "monitors", "accessories"),
}

STOP_WORDS = {
    "და",
    "ან",
    "მინდა",
    "მიყიდე",
    "იყიდე",
    "მიწოდებით",
    "მაქსიმუმ",
    "ლარად",
    "ლარი",
    "ერთი",
    "ცალი",
    "for",
    "with",
    "the",
    "and",
    "one",
    "gel",
}


def _tokenize(text: str) -> list[str]:
    cleaned = re.sub(r"[^\w\u10A0-\u10FF]+", " ", text.lower())
    return [tok for tok in cleaned.split() if len(tok) > 1 and tok not in STOP_WORDS]


def _expand_query_tokens(query: str) -> list[set[str]]:
    """Turn a Georgian or English query into synonym token groups."""
    tokens = _tokenize(query)
    groups: list[set[str]] = []
    for tok in tokens:
        group = {tok}
        # Handle combined forms like "1tb" / "1ტბ" / "512gb"
        m_tb = re.fullmatch(r"(\d+)(tb|ტბ)", tok)
        m_gb = re.fullmatch(r"(\d+)(gb|გბ)", tok)
        if m_tb:
            num = m_tb.group(1)
            group.update({f"{num}tb", f"{num} tb", f"{int(num) * 1000}", "tb"})
        elif m_gb:
            num = m_gb.group(1)
            group.update({f"{num}gb", f"{num} gb", num, "gb"})

        if tok in GEORGIAN_SYNONYMS:
            group.update(GEORGIAN_SYNONYMS[tok])
        groups.append(group)
    return groups


def _offer_search_haystack(offer: CatalogOffer) -> str:
    attr_text = " ".join(f"{k} {v}" for k, v in offer.attributes.items())
    return " ".join(
        [
            offer.sku,
            offer.name,
            offer.category,
            offer.merchant_id,
            offer.merchant_name,
            attr_text,
            offer.untrusted_content.raw_description,
        ]
    ).lower()


class CompositeCatalogProvider:
    """Combines Georgian demo fixtures, Public API feeds, and active scenario overrides."""

    def __init__(
        self,
        fixtures: GeorgianDemoFixtureProvider,
        public_api: PublicApiCatalogProvider,
        store: MerchantStore,
        settings: MerchantSettings,
    ) -> None:
        self._fixtures = fixtures
        self._public_api = public_api
        self._store = store
        self._settings = settings

    def _delivery_for_city(
        self, merchant_id: str, base_delivery: int, delivery_city: str, state: ScenarioState
    ) -> int:
        if merchant_id in state.delivery_overrides_minor:
            return state.delivery_overrides_minor[merchant_id]
        normalized_city = delivery_city.strip().lower()
        if normalized_city in {"tbilisi", "თბილისი", ""}:
            return base_delivery
        return self._settings.merchant_regional_delivery_minor

    def _apply_overrides(
        self,
        offers: list[CatalogOffer],
        state: ScenarioState,
        delivery_city: str = "Tbilisi",
    ) -> list[CatalogOffer]:
        result: list[CatalogOffer] = []
        for offer in offers:
            if offer.sku == "ssd-1tb-malicious" and not state.malicious_enabled:
                continue

            stock_qty = state.stock_overrides.get(offer.sku, offer.stock_qty)
            delivery_minor = self._delivery_for_city(
                offer.merchant_id, offer.delivery_minor, delivery_city, state
            )
            result.append(
                offer.model_copy(
                    update={
                        "stock_qty": stock_qty,
                        "in_stock": stock_qty > 0,
                        "delivery_minor": delivery_minor,
                        "total_minor": offer.unit_price_minor + delivery_minor,
                    }
                )
            )
        return result

    async def list_merchants(self, include_public_api: bool = True) -> list[MerchantProfile]:
        merchants = await self._fixtures.list_merchants()
        if include_public_api:
            merchants.extend(await self._public_api.list_merchants())
        state = self._store.get_scenario_state()
        updated: list[MerchantProfile] = []
        for merchant in merchants:
            delivery = state.delivery_overrides_minor.get(
                merchant.merchant_id, merchant.default_delivery_minor
            )
            updated.append(merchant.model_copy(update={"default_delivery_minor": delivery}))
        return updated

    async def get_merchant_profile(self, merchant_id: str) -> MerchantProfile | None:
        merchants = await self.list_merchants(include_public_api=True)
        for merchant in merchants:
            if merchant.merchant_id == merchant_id:
                return merchant
        return None

    async def list_offers(
        self,
        include_public_api: bool = True,
        delivery_city: str = "Tbilisi",
    ) -> list[CatalogOffer]:
        offers = await self._fixtures.list_offers()
        if include_public_api:
            offers.extend(await self._public_api.list_offers())
        state = self._store.get_scenario_state()
        return self._apply_overrides(offers, state, delivery_city=delivery_city)

    async def get_offer(
        self,
        merchant_id: str,
        sku: str,
        delivery_city: str = "Tbilisi",
    ) -> CatalogOffer | None:
        offers = await self.list_offers(include_public_api=True, delivery_city=delivery_city)
        for offer in offers:
            if offer.merchant_id == merchant_id and offer.sku == sku:
                return offer
        return None

    async def search_offers(
        self,
        query: str = "",
        category: str | None = None,
        max_price_minor: int | None = None,
        in_stock_only: bool = False,
        merchant_id: str | None = None,
        include_public_api: bool = True,
        delivery_city: str = "Tbilisi",
        limit: int = 20,
    ) -> list[CatalogOffer]:
        offers = await self.list_offers(
            include_public_api=include_public_api,
            delivery_city=delivery_city,
        )

        groups = _expand_query_tokens(query) if query.strip() else []
        scored: list[tuple[int, int, int, CatalogOffer]] = []

        for offer in offers:
            if merchant_id and offer.merchant_id != merchant_id:
                continue
            if category and offer.category.lower() != category.strip().lower():
                continue
            if max_price_minor is not None and offer.total_minor > max_price_minor:
                continue
            if in_stock_only and not offer.in_stock:
                continue

            score = 0
            if groups:
                haystack = _offer_search_haystack(offer)
                matched_groups = 0
                for group in groups:
                    if any(term in haystack for term in group):
                        matched_groups += 1
                if matched_groups == 0:
                    continue
                score = matched_groups

            source_priority = 0 if offer.source == "fixture" else 1
            scored.append((-score, source_priority, offer.total_minor, offer))

        scored.sort(key=lambda entry: (entry[0], entry[1], entry[2], entry[3].sku))
        return [entry[3] for entry in scored[:limit]]
