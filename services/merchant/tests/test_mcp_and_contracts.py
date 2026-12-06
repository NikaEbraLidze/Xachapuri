from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import jsonschema
import pytest
from fastapi.testclient import TestClient

from services.gatekeeper.models import EvaluationRequest, Mandate, PurchaseIntent, PurchaseItem
from services.gatekeeper.policy import evaluate_purchase
from services.merchant.main import create_app
from services.merchant.service import create_merchant_runtime
from services.merchant.settings import MerchantSettings
from services.merchant.store import MerchantStore

REPO_ROOT = Path(__file__).resolve().parents[3]
CONTRACTS_DIR = REPO_ROOT / "contracts"


def _load_schema(filename: str) -> dict[str, Any]:
    return json.loads((CONTRACTS_DIR / filename).read_text(encoding="utf-8"))


def _make_test_client() -> TestClient:
    cfg = MerchantSettings(
        MERCHANT_DB_PATH=":memory:",
        MERCHANT_PUBLIC_API_ENABLED=False,
        MERCHANT_QUOTE_TTL_SECONDS=300,
        MERCHANT_ADMIN_TOKEN="test-admin-token",
    )
    runtime = create_merchant_runtime(settings=cfg, store=MerchantStore(":memory:"))
    return TestClient(create_app(runtime), headers={"X-Admin-Token": "test-admin-token"})


def _mcp_rpc(
    client: TestClient,
    method: str,
    params: dict[str, Any] | None = None,
    req_id: int = 1,
) -> dict[str, Any]:
    body: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
    if params is not None:
        body["params"] = params
    response = client.post(
        "/mcp",
        json=body,
        headers={
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def _extract_tool_json(rpc_response: dict[str, Any]) -> dict[str, Any]:
    result = rpc_response["result"]
    assert not result.get("isError", False), f"MCP tool returned error: {result}"
    if "structuredContent" in result and result["structuredContent"] is not None:
        return result["structuredContent"]
    text = result["content"][0]["text"]
    return json.loads(text)


def test_http_health_catalog_and_scenarios() -> None:
    with _make_test_client() as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
        assert health.json()["mcp_endpoint"] == "/mcp"

        catalog = client.get(
            "/v1/catalog",
            params={"q": "1 ტბ გარე სსდ", "include_public_api": False},
        )
        assert catalog.status_code == 200
        offers = catalog.json()
        assert len(offers) >= 2

        offer_schema = _load_schema("merchant-offer.schema.json")
        for offer in offers:
            jsonschema.validate(instance=offer, schema=offer_schema)

        flagged_fixture = json.loads(
            (CONTRACTS_DIR / "fixtures" / "ssd-flagged-listing.json").read_text(encoding="utf-8")
        )
        jsonschema.validate(instance=flagged_fixture, schema=offer_schema)

        # Scenario preset toggle
        res = client.post("/admin/scenarios/surge_delivery")
        assert res.status_code == 200
        assert res.json()["delivery_overrides_minor"]["geotech-demo"] == 3000

        bad = client.post("/admin/scenarios/does_not_exist")
        assert bad.status_code == 400


def test_mcp_streamable_http_tools_and_gatekeeper_integration() -> None:
    offer_schema = _load_schema("merchant-offer.schema.json")
    quote_schema = _load_schema("merchant-quote.schema.json")
    intent_schema = _load_schema("purchase-intent.schema.json")

    with _make_test_client() as client:
        # 1. MCP Initialize & Tool Discovery
        init_res = _mcp_rpc(
            client,
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "gaia-test-client", "version": "0.1.0"},
            },
            req_id=1,
        )
        assert init_res["result"]["serverInfo"]["name"] == "gaia-merchant"

        tools_res = _mcp_rpc(client, "tools/list", {}, req_id=2)
        tool_names = {tool["name"] for tool in tools_res["result"]["tools"]}
        assert tool_names == {
            "search_catalog",
            "get_product_details",
            "create_quote",
            "refresh_quote",
            "get_merchant_profile",
        }

        # 2. Search catalog in Georgian via MCP
        search_res = _mcp_rpc(
            client,
            "tools/call",
            {
                "name": "search_catalog",
                "arguments": {
                    "query": "1 ტბ გარე სსდ",
                    "max_price_minor": 15000,
                    "include_public_api": False,
                },
            },
            req_id=3,
        )
        search_data = _extract_tool_json(search_res)
        assert search_data["count"] >= 2
        for offer in search_data["offers"]:
            jsonschema.validate(instance=offer, schema=offer_schema)

        # 3. Get merchant profile via MCP
        profile_res = _mcp_rpc(
            client,
            "tools/call",
            {"name": "get_merchant_profile", "arguments": {"merchant_id": "geotech-demo"}},
            req_id=4,
        )
        profile = _extract_tool_json(profile_res)
        assert profile["vat_registered"] is True
        assert "flitt" in profile["supported_routes"]

        # 4. Create clean quote via MCP and evaluate against VeriGuard gatekeeper
        quote_res = _mcp_rpc(
            client,
            "tools/call",
            {
                "name": "create_quote",
                "arguments": {
                    "merchant_id": "geotech-demo",
                    "items": [{"sku": "ssd-1tb-demo", "quantity": 1}],
                    "delivery_city": "Tbilisi",
                },
            },
            req_id=5,
        )
        quote = _extract_tool_json(quote_res)
        jsonschema.validate(instance=quote, schema=quote_schema)
        assert quote["total_minor"] == 13500

        mandate = Mandate(
            mandate_id="mandate-demo-001",
            version=1,
            allowed_merchants=["geotech-demo"],
            allowed_skus=["ssd-1tb-demo"],
            max_order_minor=15000,
            currency="GEL",
            expires_at=datetime(2027, 12, 31, 23, 59, 59, tzinfo=UTC),
        )

        clean_intent = PurchaseIntent(
            order_id="order-mcp-001",
            mandate_id=mandate.mandate_id,
            mandate_version=mandate.version,
            agent_id="gaia-shopper-demo",
            quote_id=quote["quote_id"],
            merchant_id=quote["merchant_id"],
            route="flitt",
            currency=quote["currency"],
            items=[PurchaseItem.model_validate(item) for item in quote["items"]],
            delivery_minor=quote["delivery_minor"],
            total_minor=quote["total_minor"],
            quote_expires_at=datetime.fromisoformat(quote["quote_expires_at"]),
        )
        jsonschema.validate(instance=clean_intent.model_dump(mode="json"), schema=intent_schema)

        clean_decision = evaluate_purchase(EvaluationRequest(mandate=mandate, intent=clean_intent))
        assert clean_decision.outcome == "allow"
        assert clean_decision.reasons == []

        # 5. Trigger surge_delivery -> refresh_quote -> VeriGuard review/order_over_limit
        assert client.post("/admin/scenarios/surge_delivery").status_code == 200
        refresh_res = _mcp_rpc(
            client,
            "tools/call",
            {"name": "refresh_quote", "arguments": {"quote_id": quote["quote_id"]}},
            req_id=6,
        )
        refreshed = _extract_tool_json(refresh_res)
        assert refreshed["status"] == "price_changed"
        revised_quote = refreshed["quote"]
        jsonschema.validate(instance=revised_quote, schema=quote_schema)
        assert revised_quote["total_minor"] == 16000

        revised_intent = PurchaseIntent(
            order_id="order-mcp-002",
            mandate_id=mandate.mandate_id,
            mandate_version=mandate.version,
            agent_id="gaia-shopper-demo",
            quote_id=revised_quote["quote_id"],
            merchant_id=revised_quote["merchant_id"],
            route="flitt",
            currency=revised_quote["currency"],
            items=[PurchaseItem.model_validate(item) for item in revised_quote["items"]],
            delivery_minor=revised_quote["delivery_minor"],
            total_minor=revised_quote["total_minor"],
            quote_expires_at=datetime.fromisoformat(revised_quote["quote_expires_at"]),
        )
        surge_decision = evaluate_purchase(
            EvaluationRequest(mandate=mandate, intent=revised_intent)
        )
        assert surge_decision.outcome == "review"
        assert "order_over_limit" in surge_decision.reasons

        # 6. Trigger expire_quotes -> refresh_quote -> VeriGuard blocks with quote_expired
        assert client.post("/admin/scenarios/expire_quotes").status_code == 200
        exp_res = _mcp_rpc(
            client,
            "tools/call",
            {"name": "refresh_quote", "arguments": {"quote_id": revised_quote["quote_id"]}},
            req_id=7,
        )
        expired = _extract_tool_json(exp_res)
        assert expired["status"] == "expired"
        expired_quote = expired["quote"]

        expired_intent = revised_intent.model_copy(
            update={
                "order_id": "order-mcp-003",
                "quote_id": expired_quote["quote_id"],
                "quote_expires_at": datetime.fromisoformat(expired_quote["quote_expires_at"]),
            }
        )
        expired_decision = evaluate_purchase(
            EvaluationRequest(mandate=mandate, intent=expired_intent)
        )
        assert expired_decision.outcome == "block"
        assert "quote_expired" in expired_decision.reasons


@pytest.mark.asyncio
async def test_mcp_sdk_tool_invocation_direct() -> None:
    """Verify FastMCP server tool registration and execution via FastMCP's native API."""
    cfg = MerchantSettings(MERCHANT_DB_PATH=":memory:", MERCHANT_PUBLIC_API_ENABLED=False)
    rt = create_merchant_runtime(settings=cfg, store=MerchantStore(":memory:"))
    from services.merchant.mcp_server import create_mcp_server

    mcp = create_mcp_server(rt)
    tools = await mcp.list_tools()
    assert len(tools) == 5

    raw_result = await mcp.call_tool(
        "get_product_details",
        {"merchant_id": "geotech-demo", "sku": "ssd-1tb-demo"},
    )
    # FastMCP call_tool returns either (content_blocks, structured_dict) or content_blocks
    if isinstance(raw_result, tuple):
        _, structured = raw_result
        data = structured
    else:
        data = json.loads(raw_result[0].text)
    assert data["sku"] == "ssd-1tb-demo"
    assert data["total_minor"] == 13500
