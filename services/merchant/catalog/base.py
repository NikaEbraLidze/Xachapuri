from typing import Protocol

from ..models import CatalogOffer, MerchantProfile


class CatalogProvider(Protocol):
    """Pluggable catalog source interface independent of backing storage or API."""

    async def list_merchants(self) -> list[MerchantProfile]:
        ...

    async def list_offers(self) -> list[CatalogOffer]:
        ...
