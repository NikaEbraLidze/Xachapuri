from __future__ import annotations

import json
from pathlib import Path

from ..models import CatalogOffer, MerchantProfile

DEFAULT_FIXTURE_PATH = Path(__file__).resolve().parent.parent / "data" / "demo_catalog.json"


class GeorgianDemoFixtureProvider:
    """Deterministic Georgian tech-shop catalog aligned with shared GAIA contracts."""

    def __init__(self, fixture_path: Path = DEFAULT_FIXTURE_PATH) -> None:
        self._fixture_path = fixture_path
        raw = json.loads(fixture_path.read_text(encoding="utf-8"))
        self._merchants = [MerchantProfile.model_validate(item) for item in raw["merchants"]]
        self._offers = [CatalogOffer.model_validate(item) for item in raw["offers"]]

    async def list_merchants(self) -> list[MerchantProfile]:
        return [merchant.model_copy(deep=True) for merchant in self._merchants]

    async def list_offers(self) -> list[CatalogOffer]:
        return [offer.model_copy(deep=True) for offer in self._offers]
