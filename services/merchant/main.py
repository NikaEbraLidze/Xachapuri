from __future__ import annotations

import hmac
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query

from .mcp_server import create_mcp_server
from .models import CatalogOffer, MerchantProfile, Quote, QuoteRefreshResult, ScenarioState
from .scenarios import SUPPORTED_SCENARIOS, apply_scenario
from .service import MerchantRuntime, create_merchant_runtime


def create_app(runtime: MerchantRuntime | None = None) -> FastAPI:
    rt = runtime or create_merchant_runtime()
    mcp = create_mcp_server(rt)
    mcp_asgi = mcp.streamable_http_app()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        async with mcp.session_manager.run():
            yield

    application = FastAPI(
        title="GAIA MCP Merchant",
        description=(
            "Agent-Ready Georgian tech-shop MCP service (Streamable HTTP at /mcp + "
            "HTTP inspection and demo scenario controls)."
        ),
        version="0.1.0",
        lifespan=lifespan,
    )

    def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
        expected = rt.settings.merchant_admin_token
        if not expected or not expected.strip():
            raise HTTPException(
                status_code=503,
                detail="Admin scenario controls are disabled; configure MERCHANT_ADMIN_TOKEN.",
            )
        if not (x_admin_token and hmac.compare_digest(x_admin_token, expected)):
            raise HTTPException(status_code=401, detail="Admin token required.")

    application.state.runtime = rt
    application.state.mcp = mcp

    @application.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "service": "merchant",
            "mcp_endpoint": "/mcp",
            "public_api_enabled": rt.settings.merchant_public_api_enabled,
            "active_scenario": rt.store.get_scenario_state().active_preset,
        }

    @application.get("/v1/merchants", response_model=list[MerchantProfile])
    async def list_merchants(include_public_api: bool = True) -> list[MerchantProfile]:
        return await rt.catalog.list_merchants(include_public_api=include_public_api)

    @application.get("/v1/catalog", response_model=list[CatalogOffer])
    async def search_catalog_http(
        q: str = "",
        category: str | None = None,
        max_price_minor: int | None = Query(default=None, ge=0),
        in_stock_only: bool = False,
        merchant_id: str | None = None,
        include_public_api: bool = True,
        delivery_city: str = "Tbilisi",
        limit: int = Query(default=20, ge=1, le=50),
    ) -> list[CatalogOffer]:
        return await rt.catalog.search_offers(
            query=q,
            category=category,
            max_price_minor=max_price_minor,
            in_stock_only=in_stock_only,
            merchant_id=merchant_id,
            include_public_api=include_public_api,
            delivery_city=delivery_city,
            limit=limit,
        )

    @application.get("/v1/quotes/{quote_id}", response_model=Quote)
    def get_quote_http(quote_id: str) -> Quote:
        quote = rt.store.get_quote(quote_id)
        if quote is None:
            raise HTTPException(status_code=404, detail=f"Quote not found: {quote_id}")
        return quote

    @application.post("/v1/quotes/{quote_id}/refresh", response_model=QuoteRefreshResult)
    async def refresh_quote_http(quote_id: str) -> QuoteRefreshResult:
        try:
            return await rt.quotes.refresh_quote(quote_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @application.get("/admin/scenarios", dependencies=[Depends(require_admin)])
    def get_scenarios() -> dict[str, Any]:
        return {
            "state": rt.store.get_scenario_state().model_dump(mode="json"),
            "supported_presets": list(SUPPORTED_SCENARIOS),
        }

    @application.post(
        "/admin/scenarios/{preset}",
        response_model=ScenarioState,
        dependencies=[Depends(require_admin)],
    )
    def trigger_scenario(preset: str) -> ScenarioState:
        try:
            return apply_scenario(rt.store, preset)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Mount FastMCP Streamable HTTP app at root so its internal /mcp route resolves directly.
    application.mount("/", mcp_asgi)
    return application


app = create_app()
