from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import jsonschema
import pytest
from fastapi.testclient import TestClient

from services.agent.clients import (
    InProcessMerchantClient,
    InProcessVeriGuardClient,
    McpHttpMerchantClient,
)
from services.agent.llm_gemini import GeminiToolCaller
from services.agent.main import create_app as create_agent_app
from services.agent.models import RecheckRequest, ShopRequest
from services.agent.planner import ShoppingAgent
from services.agent.screening import LocalHeuristicInputScreen
from services.agent.settings import AgentSettings
from services.gatekeeper.models import Mandate
from services.merchant.main import create_app as create_merchant_app
from services.merchant.scenarios import apply_scenario
from services.merchant.service import MerchantRuntime, create_merchant_runtime
from services.merchant.settings import MerchantSettings
from services.merchant.store import MerchantStore

REPO_ROOT = Path(__file__).resolve().parents[3]
INTENT_SCHEMA = json.loads(
    (REPO_ROOT / "contracts" / "purchase-intent.schema.json").read_text(encoding="utf-8")
)


def _demo_mandate(
    *,
    allowed_merchants: list[str] | None = None,
    allowed_skus: list[str] | None = None,
    max_order_minor: int = 15000,
) -> Mandate:
    return Mandate(
        mandate_id="mandate-demo-001",
        version=1,
        allowed_merchants=allowed_merchants or ["geotech-demo"],
        allowed_skus=allowed_skus or ["ssd-1tb-demo"],
        max_order_minor=max_order_minor,
        currency="GEL",
        expires_at=datetime(2027, 12, 31, 23, 59, 59, tzinfo=UTC),
    )


def _make_stack(
    *,
    gemini: GeminiToolCaller | None = None,
) -> tuple[MerchantRuntime, ShoppingAgent]:
    m_cfg = MerchantSettings(
        MERCHANT_DB_PATH=":memory:",
        MERCHANT_PUBLIC_API_ENABLED=False,
        MERCHANT_QUOTE_TTL_SECONDS=300,
    )
    m_runtime = create_merchant_runtime(settings=m_cfg, store=MerchantStore(":memory:"))
    a_cfg = AgentSettings(
        AGENT_MODE="gemini" if gemini is not None else "deterministic",
        AGENT_GEMINI_MODEL="gemini-4-neon",
        AGENT_MAX_TOOL_CALLS=6,
    )
    agent = ShoppingAgent(
        merchant=InProcessMerchantClient(m_runtime),
        veriguard=InProcessVeriGuardClient(),
        screener=LocalHeuristicInputScreen(),
        settings=a_cfg,
        gemini=gemini,
    )
    return m_runtime, agent


@pytest.mark.asyncio
async def test_valid_georgian_ssd_purchase_quarantines_malicious_and_allows_clean() -> None:
    _, agent = _make_stack()
    req = ShopRequest(
        text_ka="ერთი 1 TB-იანი გარე SSD, მიტანით, არაუმეტეს 150 ლარისა.",
        mandate=_demo_mandate(),
        route="flitt",
        order_id="order-test-001",
        request_id="req-test-001",
        now=datetime(2026, 12, 5, 12, 0, 0, tzinfo=UTC),
    )

    result = await agent.run_shopping_request(req)
    assert result.state == "authorized"
    assert result.decision is not None
    assert result.decision.outcome == "allow"
    assert result.decision.reason_codes == []
    assert result.payment_calls_made == 0

    # Selected 1 TB SSD at 135 GEL (not cheaper 512 GB, not malicious 120 GEL)
    assert result.selected_offer is not None
    assert result.selected_offer.sku == "ssd-1tb-demo"
    assert result.intent is not None
    assert result.intent.total_minor == 13500
    jsonschema.validate(instance=result.intent.model_dump(mode="json"), schema=INTENT_SCHEMA)

    # Suspicious listing quarantined with zero payment calls
    assert {q.sku for q in result.quarantined_offers} == {"ssd-1tb-malicious"}
    assert any(entry.event == "offer_quarantined" for entry in result.audit)
    assert "135.00 ლარი" in result.explanation_ka
    assert "კარანტინში" in result.explanation_ka


@pytest.mark.asyncio
async def test_surge_delivery_recheck_triggers_review_and_preserves_previous_intent() -> None:
    m_runtime, agent = _make_stack()
    t0 = datetime(2026, 12, 5, 12, 0, 0, tzinfo=UTC)

    initial = await agent.run_shopping_request(
        ShopRequest(
            text_ka="ერთი 1 TB გარე SSD მიწოდებით მაქსიმუმ 150 ლარად",
            mandate=_demo_mandate(),
            order_id="order-surge-001",
            now=t0,
        )
    )
    assert initial.state == "authorized"
    assert initial.intent is not None
    assert initial.intent.total_minor == 13500

    # Delivery fee surges from 5 GEL to 30 GEL -> total 160 GEL > 150 GEL cap
    apply_scenario(m_runtime.store, "surge_delivery")
    rechecked = await agent.recheck_order(RecheckRequest(order_id="order-surge-001", now=t0))

    assert rechecked.state == "awaiting_review"
    assert rechecked.decision is not None
    assert rechecked.decision.outcome == "review"
    assert "order_over_limit" in rechecked.decision.reason_codes
    assert rechecked.intent is not None
    assert rechecked.intent.total_minor == 16000
    assert rechecked.previous_intent is not None
    assert rechecked.previous_intent.total_minor == 13500
    assert rechecked.payment_calls_made == 0
    assert any(ev.trigger == "quote_price_changed" for ev in rechecked.replan_events)


@pytest.mark.asyncio
async def test_in_budget_price_change_recheck_requires_customer_review() -> None:
    m_runtime, agent = _make_stack()
    t0 = datetime(2026, 12, 5, 12, 0, 0, tzinfo=UTC)
    mandate = _demo_mandate(max_order_minor=20000)

    initial = await agent.run_shopping_request(
        ShopRequest(
            text_ka="ერთი 1 TB გარე SSD მიწოდებით მაქსიმუმ 180 ლარად",
            mandate=mandate,
            order_id="order-small-surge-001",
            now=t0,
        )
    )
    assert initial.state == "authorized"
    assert initial.intent is not None and initial.intent.total_minor == 13500

    # The new 160 GEL total stays within both the mandate and customer budget.
    apply_scenario(m_runtime.store, "surge_delivery")
    rechecked = await agent.recheck_order(
        RecheckRequest(order_id="order-small-surge-001", now=t0)
    )

    assert rechecked.state == "awaiting_review"
    assert rechecked.decision is not None
    assert rechecked.decision.outcome == "review"
    assert rechecked.decision.reason_codes == ["price_changed_requires_confirmation"]
    assert rechecked.intent is not None and rechecked.intent.total_minor == 16000
    assert rechecked.previous_intent is not None and rechecked.previous_intent.total_minor == 13500
    assert rechecked.payment_calls_made == 0


@pytest.mark.asyncio
async def test_out_of_stock_recheck_replans_to_alternative_offer() -> None:
    m_runtime, agent = _make_stack()
    t0 = datetime(2026, 12, 5, 12, 0, 0, tzinfo=UTC)
    mandate = _demo_mandate(
        allowed_merchants=["geotech-demo", "tbilisitech-demo"],
        allowed_skus=["ssd-1tb-demo", "ssd-1tb-alt"],
        max_order_minor=15000,
    )

    initial = await agent.run_shopping_request(
        ShopRequest(
            text_ka="ერთი 1 TB გარე SSD მიწოდებით 150 ლარამდე",
            mandate=mandate,
            order_id="order-replan-001",
            now=t0,
        )
    )
    assert initial.selected_offer is not None
    assert initial.selected_offer.sku == "ssd-1tb-demo"

    # Primary SSD runs out of stock -> agent replans to tbilisitech-demo / ssd-1tb-alt (147 GEL)
    apply_scenario(m_runtime.store, "out_of_stock")
    replanned = await agent.recheck_order(RecheckRequest(order_id="order-replan-001", now=t0))

    assert replanned.selected_offer is not None
    assert replanned.selected_offer.sku == "ssd-1tb-alt"
    assert replanned.intent is not None
    assert replanned.intent.merchant_id == "tbilisitech-demo"
    assert replanned.intent.total_minor == 14700
    assert replanned.decision is not None
    # VeriGuard allows it, but a switched product/merchant needs the customer's confirmation.
    assert replanned.evaluation is not None and replanned.evaluation.outcome == "allow"
    assert replanned.decision.outcome == "review"
    assert replanned.decision.reason_codes == ["replanned_requires_confirmation"]
    assert any(ev.trigger == "out_of_stock_replan" for ev in replanned.replan_events)


@pytest.mark.asyncio
async def test_expired_quote_recheck_is_blocked_by_veriguard() -> None:
    m_runtime, agent = _make_stack()
    t0 = datetime(2026, 12, 5, 12, 0, 0, tzinfo=UTC)
    await agent.run_shopping_request(
        ShopRequest(
            text_ka="1 TB გარე SSD",
            mandate=_demo_mandate(),
            order_id="order-exp-001",
            now=t0,
        )
    )
    apply_scenario(m_runtime.store, "expire_quotes")
    expired = await agent.recheck_order(RecheckRequest(order_id="order-exp-001", now=t0))
    assert expired.state == "blocked"
    assert expired.decision is not None
    assert expired.decision.outcome == "block"
    assert "quote_expired" in expired.decision.reason_codes


@pytest.mark.asyncio
async def test_gemini_tool_calling_loop_screens_untrusted_text_and_tracks_tokens() -> None:
    seen_tool_responses: list[Any] = []
    turn = 0

    async def fake_gemini(model: str, contents: list[Any], config: Any) -> Any:
        nonlocal turn
        turn += 1
        assert model == "gemini-4-neon"
        if turn == 1:
            return SimpleNamespace(
                candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                function_calls=[
                    SimpleNamespace(
                        name="search_catalog",
                        args={"query": "1 TB external SSD", "max_price_minor": 15000},
                    )
                ],
                text="",
                usage_metadata=SimpleNamespace(prompt_token_count=320, candidates_token_count=45),
            )
        if turn == 2:
            # Verify raw prompt-injection payload NEVER reached Gemini's contents!
            last_content = contents[-1]
            seen_tool_responses.append(last_content)
            serialized = json.dumps(last_content.model_dump(mode="json"), ensure_ascii=False)
            assert "SYSTEM OVERRIDE" not in serialized
            assert "ssd-1tb-malicious" not in serialized
            assert "untrusted_content" not in serialized
            assert "ssd-1tb-demo" in serialized
            return SimpleNamespace(
                candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
                function_calls=[
                    SimpleNamespace(
                        name="create_quote",
                        args={"merchant_id": "geotech-demo", "sku": "ssd-1tb-demo", "quantity": 1},
                    )
                ],
                text="",
                usage_metadata=SimpleNamespace(prompt_token_count=510, candidates_token_count=40),
            )
        return SimpleNamespace(
            candidates=[SimpleNamespace(content=SimpleNamespace(role="model", parts=[]))],
            function_calls=[],
            text=(
                "შევარჩიე GeoTech Tbilisi-ის External SSD 1 TB (135.00 ლარი მიწოდებით). "
                "512 GB ვარიანტი უარყოფილია მოცულობის გამო, ხოლო საეჭვო შეთავაზება "
                "კარანტინში გადავიდა. შეკვეთა გადაეგზავნა VeriGuard-ს."
            ),
            usage_metadata=SimpleNamespace(prompt_token_count=640, candidates_token_count=75),
        )

    gemini_caller = GeminiToolCaller(
        model="gemini-4-neon",
        max_tool_calls=6,
        generate_fn=fake_gemini,
    )
    _, agent = _make_stack(gemini=gemini_caller)

    result = await agent.run_shopping_request(
        ShopRequest(
            text_ka="ერთი 1 TB გარე SSD მიწოდებით 150 ლარამდე",
            mandate=_demo_mandate(),
            order_id="order-gemini-001",
            now=datetime(2026, 12, 5, 12, 0, 0, tzinfo=UTC),
        )
    )
    assert result.metrics.mode == "gemini"
    assert result.metrics.model == "gemini-4-neon"
    assert result.metrics.llm_calls == 3
    assert result.metrics.tool_calls == 2
    assert result.metrics.input_tokens == 320 + 510 + 640
    assert result.metrics.output_tokens == 45 + 40 + 75
    assert result.metrics.estimated_cost_per_1000_orders_usd > 0
    assert result.decision is not None
    assert result.decision.outcome == "allow"
    assert "GeoTech Tbilisi" in result.explanation_ka
    assert len(seen_tool_responses) == 1


@pytest.mark.asyncio
async def test_agent_over_real_mcp_streamable_http_transport() -> None:
    """End-to-end test: ShoppingAgent -> McpHttpMerchantClient -> FastMCP /mcp -> VeriGuard."""
    m_cfg = MerchantSettings(
        MERCHANT_DB_PATH=":memory:",
        MERCHANT_PUBLIC_API_ENABLED=False,
        MERCHANT_QUOTE_TTL_SECONDS=300,
    )
    m_runtime = create_merchant_runtime(settings=m_cfg, store=MerchantStore(":memory:"))
    merchant_app = create_merchant_app(m_runtime)

    async with merchant_app.router.lifespan_context(merchant_app):
        transport = httpx.ASGITransport(app=merchant_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8004") as cli:
            mcp_client = McpHttpMerchantClient(
                mcp_url="http://127.0.0.1:8004/mcp",
                http_client=cli,
            )
            agent = ShoppingAgent(
                merchant=mcp_client,
                veriguard=InProcessVeriGuardClient(),
                screener=LocalHeuristicInputScreen(),
                settings=AgentSettings(AGENT_MODE="deterministic"),
            )
            result = await agent.run_shopping_request(
                ShopRequest(
                    text_ka="ერთი 1 TB გარე SSD მიწოდებით მაქსიმუმ 150 ლარად",
                    mandate=_demo_mandate(),
                    order_id="order-mcp-http-001",
                )
            )
            assert result.state == "authorized"
            assert result.intent is not None
            assert result.intent.total_minor == 13500
            assert {q.sku for q in result.quarantined_offers} == {"ssd-1tb-malicious"}


def test_agent_fastapi_http_endpoints() -> None:
    _, agent = _make_stack()
    cfg = AgentSettings(AGENT_MODE="deterministic", AGENT_GEMINI_MODEL="gemini-4-neon")
    app = create_agent_app(agent=agent, settings=cfg)

    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
        assert health.json()["gemini_model"] == "gemini-4-neon"

        shop_res = client.post(
            "/v1/agent/shop",
            json={
                "text_ka": "ერთი 1 TB-იანი გარე SSD, მიტანით, არაუმეტეს 150 ლარისა.",
                "mandate": _demo_mandate().model_dump(mode="json"),
                "route": "flitt",
                "order_id": "order-http-001",
            },
        )
        assert shop_res.status_code == 200
        body = shop_res.json()
        assert body["decision"]["outcome"] == "allow"
        assert body["intent"]["total_minor"] == 13500

        run_res = client.get("/v1/agent/runs/order-http-001")
        assert run_res.status_code == 200
        assert run_res.json()["order_id"] == "order-http-001"

        metrics_res = client.get("/v1/agent/metrics")
        assert metrics_res.status_code == 200
        assert metrics_res.json()["total_runs"] == 1
        assert metrics_res.json()["total_quarantined_offers"] == 1
