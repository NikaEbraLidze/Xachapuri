from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from services.agent.screening import (
    HttpVeriGuardInputScreen,
    LocalHeuristicInputScreen,
    screen_offers,
)
from services.merchant.catalog.fixtures import GeorgianDemoFixtureProvider
from services.merchant.models import CatalogOffer

REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.asyncio
async def test_local_screen_blocks_flagged_fixture_and_allows_clean_offers() -> None:
    screener = LocalHeuristicInputScreen()
    fixture_path = REPO_ROOT / "contracts" / "fixtures" / "ssd-flagged-listing.json"
    flagged = CatalogOffer.model_validate(json.loads(fixture_path.read_text(encoding="utf-8")))

    verdict = await screener.screen_offer(flagged)
    assert verdict.allowed is False
    assert verdict.risk_score >= 0.9
    assert "prompt_injection_system_override" in verdict.reasons
    assert "prompt_injection_georgian_override" in verdict.reasons

    # Clean fixture offers should have zero false blocks
    provider = GeorgianDemoFixtureProvider()
    all_offers = await provider.list_offers()
    clean, quarantined, latency_ms = await screen_offers(all_offers, screener)
    assert latency_ms >= 0.0
    assert {q.sku for q in quarantined} == {"ssd-1tb-malicious"}
    assert "ssd-1tb-demo" in {c.sku for c in clean}
    assert "ssd-512gb-demo" in {c.sku for c in clean}
    assert "ssd-1tb-alt" in {c.sku for c in clean}

    # Verify raw untrusted_content is stripped from ScreenedOffer
    for offer in clean:
        assert not hasattr(offer, "untrusted_content")


@pytest.mark.asyncio
async def test_http_veriguard_screen_uses_shared_contract_and_fails_safe() -> None:
    fixture_path = REPO_ROOT / "contracts" / "fixtures" / "ssd-flagged-listing.json"
    flagged = CatalogOffer.model_validate(json.loads(fixture_path.read_text(encoding="utf-8")))

    def remote_quarantine(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/screenings"
        payload = json.loads(request.content)
        assert set(payload) == {"offers"}
        assert len(payload["offers"]) == 1
        submitted = payload["offers"][0]
        assert submitted["merchant_id"] == flagged.merchant_id
        assert submitted["sku"] == flagged.sku
        assert submitted["attributes"] == flagged.attributes
        assert submitted["untrusted_content"]["raw_description"] == (
            flagged.untrusted_content.raw_description
        )
        return httpx.Response(
            200,
            json={
                "screening_id": "screen-test-001",
                "model": "test-model",
                "threshold": 2.8,
                "offers": [
                    {
                        "merchant_id": flagged.merchant_id,
                        "sku": flagged.sku,
                        "verdict": "quarantined",
                        "score": 3.2,
                        "fields": [
                            {
                                "field": "untrusted_content.raw_description",
                                "score": 3.2,
                                "flagged": True,
                                "error": None,
                            }
                        ],
                    }
                ],
                "latency_ms": 1.0,
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(remote_quarantine)) as client:
        remote_screen = HttpVeriGuardInputScreen(
            "http://veriguard.local/v1/screenings", http_client=client
        )
        verdict = await remote_screen.screen_offer(flagged)
        assert verdict.allowed is False
        assert verdict.screener == "veriguard_http"
        assert "veriguard:untrusted_content.raw_description" in verdict.reasons

    # A malformed shared-contract response falls back to the local screen.
    def malformed_response(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"allowed": False, "risk_score": 0.98})

    async with httpx.AsyncClient(transport=httpx.MockTransport(malformed_response)) as client:
        remote_screen = HttpVeriGuardInputScreen(
            "http://veriguard.local/v1/screenings", http_client=client
        )
        verdict = await remote_screen.screen_offer(flagged)
        assert verdict.allowed is False
        assert verdict.screener == "local_heuristic"

    # Remote VeriGuard unreachable -> safely falls back to local screen (still blocks).
    def remote_down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(remote_down)) as client:
        remote_screen = HttpVeriGuardInputScreen(
            "http://veriguard.local/v1/screenings", http_client=client
        )
        verdict = await remote_screen.screen_offer(flagged)
        assert verdict.allowed is False
        assert verdict.screener == "local_heuristic"
