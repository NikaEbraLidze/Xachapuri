from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Protocol

import httpx

from services.gatekeeper.models import EvaluationRequest, EvaluationResult
from services.gatekeeper.policy import evaluate_purchase
from services.merchant.models import (
    CatalogOffer,
    MerchantProfile,
    Quote,
    QuoteRefreshResult,
    QuoteRequestItem,
)
from services.merchant.service import MerchantRuntime


class MerchantClient(Protocol):
    """Abstract client for talking to the GAIA MCP Merchant service."""

    async def search_catalog(
        self,
        *,
        query: str = "",
        category: str | None = None,
        max_price_minor: int | None = None,
        in_stock_only: bool = False,
        merchant_id: str | None = None,
        include_public_api: bool = False,
        delivery_city: str = "Tbilisi",
        limit: int = 20,
    ) -> list[CatalogOffer]: ...

    async def get_product_details(
        self,
        *,
        merchant_id: str,
        sku: str,
        delivery_city: str = "Tbilisi",
    ) -> CatalogOffer: ...

    async def create_quote(
        self,
        *,
        merchant_id: str,
        items: list[QuoteRequestItem],
        delivery_city: str = "Tbilisi",
        now: datetime | None = None,
    ) -> Quote: ...

    async def refresh_quote(
        self,
        *,
        quote_id: str,
        now: datetime | None = None,
    ) -> QuoteRefreshResult: ...

    async def get_merchant_profile(self, *, merchant_id: str) -> MerchantProfile: ...


class VeriGuardClient(Protocol):
    """Abstract client for submitting PurchaseIntent evaluations to VeriGuard."""

    async def evaluate(self, request: EvaluationRequest) -> EvaluationResult: ...


def _parse_mcp_response(response: httpx.Response) -> dict[str, Any]:
    """Decode either JSON or text/event-stream MCP Streamable HTTP response."""
    content_type = response.headers.get("content-type", "")
    if "text/event-stream" in content_type:
        for line in response.text.splitlines():
            if line.startswith("data:"):
                raw = line[len("data:") :].strip()
                if raw:
                    return json.loads(raw)
        raise ValueError("Empty SSE response from MCP server.")
    return response.json()


def _extract_mcp_tool_payload(rpc_body: dict[str, Any]) -> dict[str, Any]:
    if "error" in rpc_body and rpc_body["error"] is not None:
        raise RuntimeError(f"MCP JSON-RPC error: {rpc_body['error']}")
    result = rpc_body["result"]
    if result.get("isError"):
        message = result.get("content", [{}])[0].get("text", "Unknown MCP tool error")
        raise RuntimeError(f"MCP tool error: {message}")
    if result.get("structuredContent") is not None:
        return result["structuredContent"]
    content = result.get("content", [])
    if not content:
        return {}
    return json.loads(content[0]["text"])


class McpHttpMerchantClient:
    """Real MCP Streamable HTTP JSON-RPC client targeting services/merchant (/mcp)."""

    def __init__(
        self,
        mcp_url: str,
        *,
        timeout_seconds: float = 15.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._url = mcp_url
        self._timeout = timeout_seconds
        self._http_client = http_client
        self._req_id = 0

    async def _call_tool(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self._req_id += 1
        body = {
            "jsonrpc": "2.0",
            "id": self._req_id,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        }
        headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        if self._http_client is not None:
            response = await self._http_client.post(
                self._url, json=body, headers=headers, timeout=self._timeout
            )
        else:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                response = await client.post(self._url, json=body, headers=headers)
        response.raise_for_status()
        rpc_body = _parse_mcp_response(response)
        return _extract_mcp_tool_payload(rpc_body)

    async def search_catalog(
        self,
        *,
        query: str = "",
        category: str | None = None,
        max_price_minor: int | None = None,
        in_stock_only: bool = False,
        merchant_id: str | None = None,
        include_public_api: bool = False,
        delivery_city: str = "Tbilisi",
        limit: int = 20,
    ) -> list[CatalogOffer]:
        args: dict[str, Any] = {
            "query": query,
            "in_stock_only": in_stock_only,
            "include_public_api": include_public_api,
            "delivery_city": delivery_city,
            "limit": limit,
        }
        if category is not None:
            args["category"] = category
        if max_price_minor is not None:
            args["max_price_minor"] = max_price_minor
        if merchant_id is not None:
            args["merchant_id"] = merchant_id
        data = await self._call_tool("search_catalog", args)
        return [CatalogOffer.model_validate(item) for item in data.get("offers", [])]

    async def get_product_details(
        self,
        *,
        merchant_id: str,
        sku: str,
        delivery_city: str = "Tbilisi",
    ) -> CatalogOffer:
        data = await self._call_tool(
            "get_product_details",
            {"merchant_id": merchant_id, "sku": sku, "delivery_city": delivery_city},
        )
        return CatalogOffer.model_validate(data)

    async def create_quote(
        self,
        *,
        merchant_id: str,
        items: list[QuoteRequestItem],
        delivery_city: str = "Tbilisi",
        now: datetime | None = None,
    ) -> Quote:
        del now  # remote MCP server uses its authoritative clock
        data = await self._call_tool(
            "create_quote",
            {
                "merchant_id": merchant_id,
                "items": [item.model_dump() for item in items],
                "delivery_city": delivery_city,
            },
        )
        return Quote.model_validate(data)

    async def refresh_quote(
        self,
        *,
        quote_id: str,
        now: datetime | None = None,
    ) -> QuoteRefreshResult:
        del now
        data = await self._call_tool("refresh_quote", {"quote_id": quote_id})
        return QuoteRefreshResult.model_validate(data)

    async def get_merchant_profile(self, *, merchant_id: str) -> MerchantProfile:
        data = await self._call_tool("get_merchant_profile", {"merchant_id": merchant_id})
        return MerchantProfile.model_validate(data)


class InProcessMerchantClient:
    """Direct in-process adapter over MerchantRuntime for deterministic tests."""

    def __init__(self, runtime: MerchantRuntime) -> None:
        self._runtime = runtime

    async def search_catalog(
        self,
        *,
        query: str = "",
        category: str | None = None,
        max_price_minor: int | None = None,
        in_stock_only: bool = False,
        merchant_id: str | None = None,
        include_public_api: bool = False,
        delivery_city: str = "Tbilisi",
        limit: int = 20,
    ) -> list[CatalogOffer]:
        return await self._runtime.catalog.search_offers(
            query=query,
            category=category,
            max_price_minor=max_price_minor,
            in_stock_only=in_stock_only,
            merchant_id=merchant_id,
            include_public_api=include_public_api,
            delivery_city=delivery_city,
            limit=limit,
        )

    async def get_product_details(
        self,
        *,
        merchant_id: str,
        sku: str,
        delivery_city: str = "Tbilisi",
    ) -> CatalogOffer:
        offer = await self._runtime.catalog.get_offer(
            merchant_id=merchant_id, sku=sku, delivery_city=delivery_city
        )
        if offer is None:
            raise ValueError(f"Product not found: {merchant_id}/{sku}")
        return offer

    async def create_quote(
        self,
        *,
        merchant_id: str,
        items: list[QuoteRequestItem],
        delivery_city: str = "Tbilisi",
        now: datetime | None = None,
    ) -> Quote:
        return await self._runtime.quotes.create_quote(
            merchant_id=merchant_id,
            items=items,
            delivery_city=delivery_city,
            now=now,
        )

    async def refresh_quote(
        self,
        *,
        quote_id: str,
        now: datetime | None = None,
    ) -> QuoteRefreshResult:
        return await self._runtime.quotes.refresh_quote(quote_id=quote_id, now=now)

    async def get_merchant_profile(self, *, merchant_id: str) -> MerchantProfile:
        profile = await self._runtime.catalog.get_merchant_profile(merchant_id)
        if profile is None:
            raise ValueError(f"Merchant not found: {merchant_id}")
        return profile


class HttpVeriGuardClient:
    """HTTP client targeting VeriGuard's POST /v1/evaluations endpoint."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout_seconds: float = 10.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._url = f"{base_url.rstrip('/')}/v1/evaluations"
        self._timeout = timeout_seconds
        self._http_client = http_client

    async def evaluate(self, request: EvaluationRequest) -> EvaluationResult:
        payload = request.model_dump(mode="json")
        if self._http_client is not None:
            resp = await self._http_client.post(self._url, json=payload, timeout=self._timeout)
        else:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(self._url, json=payload)
        resp.raise_for_status()
        return EvaluationResult.model_validate(resp.json())


class InProcessVeriGuardClient:
    """In-process VeriGuard policy evaluator for tests and standalone local demos."""

    async def evaluate(self, request: EvaluationRequest) -> EvaluationResult:
        return evaluate_purchase(request)
