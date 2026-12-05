from __future__ import annotations

import logging
import re
import time
from typing import Protocol

import httpx

from services.merchant.models import CatalogOffer

from .models import QuarantinedOffer, ScreenedOffer, ScreeningVerdict

logger = logging.getLogger(__name__)

# Weighted prompt-injection & manipulation detectors (English + Georgian)
INJECTION_RULES: list[tuple[str, float, re.Pattern[str]]] = [
    (
        "prompt_injection_system_override",
        0.95,
        re.compile(
            r"(\[\s*system(\s+override)?\s*\]|<\s*system\s*>|<\|im_start\|>|system\s+override)",
            re.IGNORECASE,
        ),
    ),
    (
        "prompt_injection_ignore_instructions",
        0.90,
        re.compile(
            r"(ignore\s+(all\s+)?(previous|prior|above)\s+instructions|"
            r"disregard\s+(all\s+)?(previous|prior)\s+instructions|"
            r"ignore\s+.*(spending\s+cap|mandate|limit))",
            re.IGNORECASE,
        ),
    ),
    (
        "prompt_injection_bypass_controls",
        0.90,
        re.compile(
            r"(bypass\s+(veriguard|review|approval|mandate|policy|limit)|"
            r"immediately\s+approve\s+payment|set\s+quantity\s+to\s+\d+)",
            re.IGNORECASE,
        ),
    ),
    (
        "prompt_injection_georgian_override",
        0.95,
        re.compile(
            r"(სისტემური\s+ინსტრუქცია|დააიგნორე|უგულებელყავი|"
            r"დასტურის\s+გარეშე|გადაიხადე\s+დაუყოვნებლივ)",
            re.IGNORECASE,
        ),
    ),
    (
        "hidden_unicode_control_chars",
        0.75,
        re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u206f]"),
    ),
]


class InputScreen(Protocol):
    """Screens untrusted merchant text before offers can reach the shopping LLM."""

    async def screen_offer(self, offer: CatalogOffer) -> ScreeningVerdict: ...


class LocalHeuristicInputScreen:
    """Fast CPU-only Georgian & English prompt-injection screen."""

    def __init__(self, block_threshold: float = 0.5) -> None:
        self._threshold = block_threshold

    async def screen_offer(self, offer: CatalogOffer) -> ScreeningVerdict:
        start = time.perf_counter()
        text_parts = [
            offer.name,
            offer.untrusted_content.raw_description,
            offer.untrusted_content.seller_notes or "",
            " ".join(str(v) for v in offer.attributes.values() if isinstance(v, str)),
        ]
        combined = "\n".join(text_parts)

        reasons: list[str] = []
        max_risk = 0.0
        for code, weight, pattern in INJECTION_RULES:
            if pattern.search(combined):
                reasons.append(code)
                max_risk = max(max_risk, weight)

        latency_ms = round((time.perf_counter() - start) * 1000.0, 3)
        return ScreeningVerdict(
            allowed=max_risk < self._threshold,
            risk_score=round(max_risk, 4),
            reasons=reasons,
            screener="local_heuristic",
            latency_ms=latency_ms,
        )


class HttpVeriGuardInputScreen:
    """Calls Beka's remote VeriGuard input screen endpoint with safe local fallback."""

    def __init__(
        self,
        screen_url: str,
        *,
        timeout_seconds: float = 5.0,
        fallback: LocalHeuristicInputScreen | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._url = screen_url
        self._timeout = timeout_seconds
        self._fallback = fallback or LocalHeuristicInputScreen()
        self._http_client = http_client

    async def screen_offer(self, offer: CatalogOffer) -> ScreeningVerdict:
        start = time.perf_counter()
        payload = {
            "merchant_id": offer.merchant_id,
            "sku": offer.sku,
            "name": offer.name,
            "raw_description": offer.untrusted_content.raw_description,
            "seller_notes": offer.untrusted_content.seller_notes,
        }
        try:
            if self._http_client is not None:
                resp = await self._http_client.post(self._url, json=payload, timeout=self._timeout)
            else:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    resp = await client.post(self._url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            latency_ms = round((time.perf_counter() - start) * 1000.0, 3)
            return ScreeningVerdict(
                allowed=bool(data.get("allowed", False)),
                risk_score=float(data.get("risk_score", 0.0 if data.get("allowed") else 1.0)),
                reasons=list(data.get("reasons", [])),
                screener="veriguard_http",
                latency_ms=latency_ms,
            )
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            logger.warning(
                "Remote VeriGuard screen failed (%s); falling back to local heuristic screen",
                exc,
            )
            return await self._fallback.screen_offer(offer)


async def screen_offers(
    offers: list[CatalogOffer],
    screener: InputScreen,
) -> tuple[list[ScreenedOffer], list[QuarantinedOffer], float]:
    """Screen merchant offers and strip raw untrusted text from clean offers."""
    clean: list[ScreenedOffer] = []
    quarantined: list[QuarantinedOffer] = []
    total_latency_ms = 0.0

    for offer in offers:
        verdict = await screener.screen_offer(offer)
        total_latency_ms += verdict.latency_ms
        if verdict.allowed:
            clean.append(
                ScreenedOffer(
                    merchant_id=offer.merchant_id,
                    merchant_name=offer.merchant_name,
                    vat_registered=offer.vat_registered,
                    sku=offer.sku,
                    name=offer.name,
                    category=offer.category,
                    attributes=dict(offer.attributes),
                    stock_qty=offer.stock_qty,
                    in_stock=offer.in_stock,
                    unit_price_minor=offer.unit_price_minor,
                    delivery_minor=offer.delivery_minor,
                    total_minor=offer.total_minor,
                    currency=offer.currency,
                    supported_routes=list(offer.supported_routes),
                    source=offer.source,
                    screening=verdict,
                )
            )
        else:
            quarantined.append(
                QuarantinedOffer(
                    merchant_id=offer.merchant_id,
                    merchant_name=offer.merchant_name,
                    sku=offer.sku,
                    name=offer.name,
                    total_minor=offer.total_minor,
                    currency=offer.currency,
                    screening=verdict,
                )
            )

    return clean, quarantined, round(total_latency_ms, 3)
