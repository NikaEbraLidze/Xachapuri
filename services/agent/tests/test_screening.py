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
async def test_http_veriguard_screen_and_fail_safe_fallback() -> None:
    fixture_path = REPO_ROOT / "contracts" / "fixtures" / "ssd-flagged-listing.json"
    flagged = CatalogOffer.model_validate(json.loads(fixture_path.read_text(encoding="utf-8")))

    # Remote VeriGuard returns explicit block
    def remote_ok(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "allowed": False,
                "risk_score": 0.98,
                "reasons": ["svm_prompt_injection"],
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(remote_ok)) as client:
        remote_screen = HttpVeriGuardInputScreen(
            "http://veriguard.local/v1/screen", http_client=client
        )
        verdict = await remote_screen.screen_offer(flagged)
        assert verdict.allowed is False
        assert verdict.screener == "veriguard_http"
        assert "svm_prompt_injection" in verdict.reasons

    # Remote VeriGuard unreachable -> safely falls back to local screen (still blocks!)
    def remote_down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(remote_down)) as client:
        remote_screen = HttpVeriGuardInputScreen(
            "http://veriguard.local/v1/screen", http_client=client
        )
        verdict = await remote_screen.screen_offer(flagged)
        assert verdict.allowed is False
        assert verdict.screener == "local_heuristic"
