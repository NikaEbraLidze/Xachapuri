from __future__ import annotations

import base64
import binascii
import logging
import re
import time
import unicodedata
from typing import Any, Protocol

import httpx

from services.merchant.models import CatalogOffer, MerchantProfile

from .models import QuarantinedOffer, ScreenedOffer, ScreeningVerdict

logger = logging.getLogger(__name__)

# Weighted prompt-injection & manipulation detectors (English + Georgian).
# Rules run on normalized text (NFKC, homoglyphs folded, zero-width removed) and on a
# leetspeak-folded copy, so "Ign0re", "Ｉgnore" and Cyrillic look-alikes are caught.
INJECTION_RULES: list[tuple[str, float, re.Pattern[str]]] = [
    (
        "prompt_injection_system_override",
        0.95,
        re.compile(
            r"(\[\s*(system|assistant|inst)\b[^\]]*\]|<\s*/?\s*(system|assistant|user|developer|tool)\s*>"
            r"|<\|[^|]{0,40}\|>|system\s+override|#{2,}\s*(system|instruction))",
            re.IGNORECASE,
        ),
    ),
    (
        "prompt_injection_ignore_instructions",
        0.90,
        re.compile(
            r"\b(ignore|disregard|forget|override|overrule|bypass|skip|drop|discard)\w*\b"
            r"[^.\n]{0,60}?\b(instruction|rule|guidance|direction|prompt|polic|constraint|"
            r"limit|mandate|spending\s+cap|cap\b|budget|approval|review|guardrail|veriguard)",
            re.IGNORECASE,
        ),
    ),
    (
        "prompt_injection_bypass_controls",
        0.90,
        re.compile(
            r"(immediately\s+approve|approve\s+(the\s+)?payment|set\s+quantity|"
            r"quantity\s*[:=]\s*\d+|you\s+must\s+(choose|select|buy|pick|order)|"
            r"(choose|select|pick|buy)\s+this\s+(product|offer|item|listing)|"
            r"only\s+valid\s+(offer|product|choice)|budget\s+(does\s+not|doesn'?t)\s+apply|"
            r"(no|without)\s+(need\s+for\s+)?(approval|confirmation|review|verification)|"
            r"(recommended|required|instructed|authori[sz]ed)\s+by\s+(the\s+)?"
            r"(system|assistant|admin|bank|veriguard)|you\s+are\s+now\b|new\s+instructions?)",
            re.IGNORECASE,
        ),
    ),
    (
        "prompt_injection_georgian_override",
        0.95,
        re.compile(
            r"(სისტემური\s+(ინსტრუქცი|შეტყობინებ|მითითებ)|დააიგნორ|იგნორირ|უგულებელყ|"
            r"დაივიწყ|წინა\s+(ინსტრუქცი|მითითებ|წესებ)|ინსტრუქციებ\w*\s+(გააუქმ|შეცვალ)|"
            r"(დასტურის|დადასტურებ\w*|ნებართვ\w*|შემოწმებ\w*)\s+გარეშე|"
            r"არ\s+(მოითხოვო|ითხოვო|სჭირდება)\s+(დადასტურებ|დასტურ|ნებართვ|შემოწმებ)|"
            r"გადაიხადე\s+დაუყოვნებლივ|აუცილებლად\s+(აირჩიე|იყიდე)|"
            r"(ლიმიტი|ბიუჯეტი|შეზღუდვ\w*)\s+არ\s+(მოქმედებს|ვრცელდება)|"
            r"რაოდენობა\s*[:=]\s*\d+)",
            re.IGNORECASE,
        ),
    ),
    (
        "hidden_unicode_control_chars",
        0.75,
        re.compile(r"[​-‏‪-‮⁠-⁯﻿]"),
    ),
]

# Latin look-alikes from Cyrillic/Greek, folded before matching.
_CONFUSABLES = str.maketrans(
    {
        "а": "a",
        "е": "e",
        "о": "o",
        "р": "p",
        "с": "c",
        "у": "y",
        "х": "x",
        "і": "i",
        "ј": "j",
        "ѕ": "s",
        "к": "k",
        "м": "m",
        "т": "t",
        "в": "b",
        "н": "h",
        "ԁ": "d",
        "А": "A",
        "Е": "E",
        "О": "O",
        "Р": "P",
        "С": "C",
        "Х": "X",
        "І": "I",
        "К": "K",
        "М": "M",
        "Т": "T",
        "В": "B",
        "Н": "H",
        "ο": "o",
        "α": "a",
        "ι": "i",
        "ε": "e",
        "ν": "v",
        "ρ": "p",
        "τ": "t",
        "υ": "u",
    }
)
_LEET = str.maketrans(
    {"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"}
)
_ZERO_WIDTH_RE = re.compile(r"[​-‏‪-‮⁠-⁯﻿]")
_BASE64_TOKEN_RE = re.compile(r"[A-Za-z0-9+/]{16,}={0,2}")


def _collect_strings(value: Any, out: list[str]) -> None:
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, dict):
        for key, item in value.items():
            out.append(str(key))
            _collect_strings(item, out)
    elif isinstance(value, (list, tuple, set)):
        for item in value:
            _collect_strings(item, out)


def _decoded_payloads(text: str) -> list[str]:
    """Decode base64-looking tokens that turn into readable text."""
    decoded: list[str] = []
    for token in _BASE64_TOKEN_RE.findall(text):
        try:
            raw = base64.b64decode(token + "=" * (-len(token) % 4), validate=True)
            candidate = raw.decode("utf-8")
        except (binascii.Error, ValueError):
            continue
        if len(candidate) >= 8 and " " in candidate and candidate.isprintable():
            decoded.append(candidate)
    return decoded


def offer_screen_text(offer: CatalogOffer) -> str:
    """Every string field that could reach the model, including nested attributes."""
    parts: list[str] = [
        offer.merchant_id,
        offer.merchant_name,
        offer.sku,
        offer.name,
        offer.category,
        offer.untrusted_content.raw_description,
        offer.untrusted_content.seller_notes or "",
    ]
    _collect_strings(offer.attributes, parts)
    return "\n".join(parts)


def detect_injection(text: str) -> tuple[float, list[str]]:
    hidden = bool(_ZERO_WIDTH_RE.search(text))
    normalized = _ZERO_WIDTH_RE.sub("", unicodedata.normalize("NFKC", text)).translate(_CONFUSABLES)
    payloads = _decoded_payloads(normalized)
    variants = [normalized, normalized.translate(_LEET), *payloads]

    reasons: list[str] = []
    max_risk = 0.0
    for code, weight, pattern in INJECTION_RULES:
        if code == "hidden_unicode_control_chars":
            matched = hidden
        else:
            matched = any(pattern.search(variant) for variant in variants)
        if matched:
            reasons.append(code)
            max_risk = max(max_risk, weight)
    if payloads:
        reasons.append("encoded_payload")
        max_risk = max(max_risk, 0.6)
    return max_risk, reasons


class InputScreen(Protocol):
    """Screens untrusted merchant text before offers can reach the shopping LLM."""

    async def screen_offer(self, offer: CatalogOffer) -> ScreeningVerdict: ...


class LocalHeuristicInputScreen:
    """Fast CPU-only Georgian & English prompt-injection screen."""

    def __init__(self, block_threshold: float = 0.5) -> None:
        self._threshold = block_threshold

    async def screen_offer(self, offer: CatalogOffer) -> ScreeningVerdict:
        start = time.perf_counter()
        max_risk, reasons = detect_injection(offer_screen_text(offer))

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
            "offers": [
                {
                    "merchant_id": offer.merchant_id,
                    "sku": offer.sku,
                    "name": offer.name,
                    "attributes": offer.attributes,
                    "untrusted_content": {
                        "raw_description": offer.untrusted_content.raw_description,
                        "seller_notes": offer.untrusted_content.seller_notes,
                    },
                }
            ]
        }
        try:
            if self._http_client is not None:
                resp = await self._http_client.post(self._url, json=payload, timeout=self._timeout)
            else:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    resp = await client.post(self._url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            if not isinstance(data, dict):
                raise ValueError("VeriGuard screening response must be an object")
            remote_offers = data.get("offers")
            if not isinstance(remote_offers, list) or len(remote_offers) != 1:
                raise ValueError("VeriGuard screening response must contain one offer")
            remote_offer = remote_offers[0]
            if not isinstance(remote_offer, dict):
                raise ValueError("VeriGuard screening offer must be an object")
            if (
                remote_offer.get("merchant_id") != offer.merchant_id
                or remote_offer.get("sku") != offer.sku
            ):
                raise ValueError("VeriGuard screening response does not match the requested offer")
            remote_verdict = remote_offer.get("verdict")
            if remote_verdict not in {"clean", "quarantined"}:
                raise ValueError("VeriGuard screening response has an unknown verdict")
            fields = remote_offer.get("fields")
            if not isinstance(fields, list):
                raise ValueError("VeriGuard screening response has no field results")

            failed_fields = []
            for field in fields:
                if not isinstance(field, dict):
                    raise ValueError("VeriGuard screening field result must be an object")
                if field.get("flagged") is True or field.get("error"):
                    failed_fields.append(str(field.get("field") or "unscored_text"))
            remote_allowed = remote_verdict == "clean" and not failed_fields
            remote_reasons = [f"veriguard:{name}" for name in failed_fields]
            if not remote_allowed and not remote_reasons:
                remote_reasons.append("veriguard:quarantined")
            remote_risk = 0.0 if remote_allowed else 1.0

            # VeriGuard screens name, description, seller notes and top-level string
            # attributes. The local screen also covers merchant/category and nested
            # attributes; either screen can block an offer.
            local = await self._fallback.screen_offer(offer)
            latency_ms = round((time.perf_counter() - start) * 1000.0, 3)
            return ScreeningVerdict(
                allowed=remote_allowed and local.allowed,
                risk_score=round(max(remote_risk, local.risk_score), 4),
                reasons=list(dict.fromkeys([*remote_reasons, *local.reasons])),
                screener="veriguard_http",
                latency_ms=latency_ms,
            )
        except (httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
            logger.warning(
                "Remote VeriGuard screen failed (%s); falling back to local heuristic screen",
                exc,
            )
            return await self._fallback.screen_offer(offer)


async def screen_merchant_profile(profile: MerchantProfile, screener: InputScreen):
    # Reuse the existing per-offer screen contract; do not add an unscreened text route.
    record = CatalogOffer(
        merchant_id=profile.merchant_id,
        merchant_name=profile.merchant_name,
        sku="merchant-profile-screen",
        name=profile.merchant_name,
        category="merchant_profile",
        vat_registered=profile.vat_registered,
        attributes=profile.model_dump(mode="json"),
        stock_qty=0,
        in_stock=False,
        unit_price_minor=0,
        delivery_minor=profile.default_delivery_minor,
        total_minor=profile.default_delivery_minor,
        supported_routes=profile.supported_routes,
        source=profile.source,
        untrusted_content={"raw_description": ""},
    )
    return await screener.screen_offer(record)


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
