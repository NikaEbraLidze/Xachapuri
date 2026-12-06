from __future__ import annotations

from dataclasses import dataclass

import httpx

from .catalog.composite import CompositeCatalogProvider
from .catalog.fixtures import GeorgianDemoFixtureProvider
from .catalog.public_api import PublicApiCatalogProvider
from .quotes import QuoteEngine
from .settings import MerchantSettings
from .settings import settings as default_settings
from .store import MerchantStore


@dataclass
class MerchantRuntime:
    settings: MerchantSettings
    store: MerchantStore
    catalog: CompositeCatalogProvider
    quotes: QuoteEngine


def create_merchant_runtime(
    *,
    settings: MerchantSettings | None = None,
    store: MerchantStore | None = None,
    http_client: httpx.AsyncClient | None = None,
) -> MerchantRuntime:
    cfg = settings or default_settings
    db = store or MerchantStore(cfg.merchant_db_path)
    fixtures = GeorgianDemoFixtureProvider()
    public_api = PublicApiCatalogProvider(store=db, settings=cfg, http_client=http_client)
    catalog = CompositeCatalogProvider(
        fixtures=fixtures,
        public_api=public_api,
        store=db,
        settings=cfg,
    )
    quotes = QuoteEngine(catalog=catalog, store=db, settings=cfg)
    return MerchantRuntime(settings=cfg, store=db, catalog=catalog, quotes=quotes)
