"""Offer Ladder invariants: real quote engine and independent rule checks."""

import json
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import jsonschema
import pytest

from services.agent.clients import InProcessMerchantClient
from services.agent.offer_ladder import LadderRequest, ladder_events, rule_checks, today
from services.agent.screening import LocalHeuristicInputScreen
from services.agent.settings import AgentSettings
from services.merchant.service import create_merchant_runtime
from services.merchant.settings import MerchantSettings
from services.merchant.store import MerchantStore


def setup():
    rt = create_merchant_runtime(
        settings=MerchantSettings(MERCHANT_PUBLIC_API_ENABLED=False, MERCHANT_DB_PATH=":memory:"),
        store=MerchantStore(":memory:"),
    )
    return rt, SimpleNamespace(
        _merchant=InProcessMerchantClient(rt), _screener=LocalHeuristicInputScreen()
    )


@pytest.mark.asyncio
async def test_catalog_count_schema_and_independent_rejections():
    rt, agent = setup()
    offers = await rt.catalog.list_offers(include_public_api=False)
    schema = json.loads(Path("contracts/merchant-offer.schema.json").read_text())
    assert len(offers) == 60
    assert len(await rt.catalog.list_merchants(include_public_api=False)) == 6
    assert len({o.attributes["model_id"] for o in offers}) == 20
    assert len({(o.merchant_id, o.sku) for o in offers}) == 60
    for o in offers:
        jsonschema.validate(o.model_dump(), schema)
        assert "Test" in o.merchant_name and o.attributes["test_data"]
        assert o.total_minor == o.unit_price_minor + o.delivery_minor
    anchor = [o for o in offers if o.attributes["model_id"] == "ssd-1tb"]
    assert 4 <= len(anchor) <= 6
    grant = dict(
        allowed_merchants=[o.merchant_id for o in anchor],
        allowed_skus=[o.sku for o in anchor],
        allowed_routes=["stripe"],
    )
    checks = {}
    for o in anchor:
        verdict = await agent._screener.screen_offer(o)
        checks[o.total_minor] = rule_checks(
            o,
            model_id="ssd-1tb",
            cap_minor=15000,
            deadline=today() + timedelta(days=1),
            grant=grant,
            route="stripe",
            safe=verdict.allowed,
        )
    assert not checks[18000]["budget_including_delivery"]
    assert not checks[15500]["budget_including_delivery"]
    assert checks[14500]["budget_including_delivery"] and not checks[14500]["delivery_by_deadline"]
    assert all(checks[13500].values())
    assert not checks[12500]["in_stock"]
    assert not checks[11500]["input_screen"]
    # Altered delivery or model must change the decision; no winning supplier ID is special.
    candidate = next(o for o in anchor if o.total_minor == 13500)
    changed = candidate.model_copy(
        update={"attributes": {**candidate.attributes, "delivery_days": 4}}
    )
    assert not all(
        rule_checks(
            changed,
            model_id="ssd-1tb",
            cap_minor=15000,
            deadline=today() + timedelta(days=1),
            grant=grant,
            route="stripe",
            safe=True,
        ).values()
    )
    alternative = next(o for o in anchor if o.total_minor == 14500)
    now_on_time = alternative.model_copy(
        update={"attributes": {**alternative.attributes, "delivery_days": 1}}
    )
    assert all(
        rule_checks(
            now_on_time,
            model_id="ssd-1tb",
            cap_minor=15000,
            deadline=today() + timedelta(days=1),
            grant=grant,
            route="stripe",
            safe=True,
        ).values()
    )


@pytest.mark.asyncio
async def test_delivery_promise_is_bound_to_quote_and_guard_blocks_missing_or_late_date():
    from services.gatekeeper.models import EvaluationRequest, Mandate, PurchaseIntent
    from services.gatekeeper.policy import evaluate_purchase
    from services.merchant.models import QuoteRequestItem

    rt, _ = setup()
    quote = await rt.quotes.create_quote(
        "geotech-demo", [QuoteRequestItem(sku="ssd-1tb-demo", quantity=1)]
    )
    assert quote.delivery_date == today() + timedelta(days=1)
    intent = PurchaseIntent(
        order_id="deadline-test",
        mandate_id="deadline-grant",
        mandate_version=1,
        quote_id=quote.quote_id,
        merchant_id=quote.merchant_id,
        route="stripe",
        currency="GEL",
        items=[item.model_dump() for item in quote.items],
        delivery_minor=quote.delivery_minor,
        total_minor=quote.total_minor,
        quote_expires_at=quote.quote_expires_at,
        delivery_date=quote.delivery_date,
        deliver_by=today(),
    )
    mandate = Mandate(
        mandate_id="deadline-grant",
        version=1,
        allowed_merchants=[quote.merchant_id],
        allowed_skus=["ssd-1tb-demo"],
        max_order_minor=15000,
        currency="GEL",
        expires_at=quote.quote_expires_at,
    )
    decision = evaluate_purchase(EvaluationRequest(mandate=mandate, intent=intent))
    assert decision.outcome == "block" and "delivery_deadline_missed" in decision.reasons
    missing = intent.model_copy(update={"delivery_date": None})
    assert evaluate_purchase(EvaluationRequest(mandate=mandate, intent=missing)).outcome == "block"
    # A changed merchant promise invalidates an already reserved quote, even at the same price.
    for offer in rt.catalog._fixtures._offers:
        if offer.merchant_id == "geotech-demo" and offer.sku == "ssd-1tb-demo":
            offer.attributes["delivery_days"] = 4
    changed = await rt.quotes.refresh_quote(quote.quote_id)
    assert changed.status == "price_changed"
    assert "delivery_date_changed" in changed.reasons
    assert changed.quote.quote_digest != quote.quote_digest


@pytest.mark.asyncio
async def test_130_cap_never_calls_decision_checkout_or_payments():
    rt, agent = setup()
    offers = await rt.catalog.list_offers(include_public_api=False)
    grant = dict(
        mandate_id="test-mandate",
        version=1,
        agent_id="test-agent",
        max_order_minor=13000,
        allowed_merchants=list({o.merchant_id for o in offers}),
        allowed_skus=list({o.sku for o in offers}),
        allowed_routes=["stripe"],
    )
    calls = []

    def respond(request):
        calls.append((request.method, request.url.path))
        if request.url.path == "/v1/mandates/test-mandate":
            return httpx.Response(200, json={"status": "active", "mandate": grant})
        if request.url.path == "/v1/profile":
            return httpx.Response(
                200,
                json={
                    "app_env": "test",
                    "payment_provider": "stripe",
                    "mode": "sandbox",
                    "autopay_enabled": True,
                },
            )
        raise AssertionError(f"Unexpected downstream call: {request.url}")

    cfg = AgentSettings(OFFER_LADDER_ARRIVAL_SECONDS=0)
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        events = [
            e
            async for e in ladder_events(
                agent,
                cfg,
                LadderRequest(
                    run_id=str(uuid4()),
                    mandate_id="test-mandate",
                    model_id="ssd-1tb",
                    cap_minor=13000,
                ),
                client,
            )
        ]
    assert events[-1] == {"type": "no_qualifying_offer", "payment_calls": 0}
    rows = [e for e in events if e["type"] == "offer"]
    assert rows and not any(e["qualifies"] for e in rows)
    assert [e["offer"]["total_minor"] for e in rows] == sorted(
        [e["offer"]["total_minor"] for e in rows], reverse=True
    )
    assert all(method == "GET" for method, _ in calls)
