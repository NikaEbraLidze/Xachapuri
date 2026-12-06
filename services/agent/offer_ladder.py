"""Script supplier arrivals, independently evaluate rules, then use VeriGuard authority.

All catalog data is test data. No winner, verdict, receipt or provider outcome is scripted.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any, Literal
from urllib.parse import quote as urlquote

import httpx
from pydantic import BaseModel, ConfigDict, Field

from services.merchant.models import CatalogOffer, QuoteRequestItem

from .screening import screen_merchant_profile


class LadderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: str = Field(pattern=r"^[a-zA-Z0-9-]{8,64}$")
    mandate_id: str = Field(min_length=1, max_length=100)
    model_id: str = Field(min_length=1, max_length=100)
    cap_minor: int = Field(gt=0, le=1000000, strict=True)
    route: Literal["flitt", "stripe", "solana_devnet"] | None = None


def today():
    # Georgian test delivery dates use UTC+4 (no daylight saving), including on Windows.
    return datetime.now(timezone(timedelta(hours=4))).date()


def rule_checks(
    offer: CatalogOffer,
    *,
    model_id: str,
    cap_minor: int,
    deadline,
    grant: dict[str, Any],
    route: str,
    safe: bool,
) -> dict[str, bool]:
    days = offer.attributes.get("delivery_days")
    return {
        "exact_model": offer.attributes.get("model_id") == model_id,
        "budget_including_delivery": offer.total_minor <= cap_minor,
        "in_stock": offer.in_stock and offer.stock_qty >= 1,
        "delivery_by_deadline": type(days) is int
        and days >= 0
        and today() + timedelta(days=days) <= deadline,
        "permitted_supplier": offer.merchant_id in grant["allowed_merchants"],
        "permitted_sku": offer.sku in grant["allowed_skus"],
        "payment_route": route in offer.supported_routes and route in grant["allowed_routes"],
        "input_screen": safe,
    }


async def test_catalog(agent):
    return await agent._merchant.search_catalog(
        category="storage", include_public_api=False, in_stock_only=False, limit=100
    )


async def ladder_events(agent, cfg, req: LadderRequest, client: httpx.AsyncClient):
    guard = cfg.veriguard_base_url.rstrip("/")
    pay = cfg.payment_service_url.rstrip("/")

    async def call(method, url, body=None):
        response = await client.request(method, url, json=body, timeout=90)
        response.raise_for_status()
        return response.json()

    payment_calls = 0
    order_id = f"ladder-{req.run_id}"
    try:
        profile = await call("GET", f"{guard}/v1/profile")
        if profile.get("app_env") not in ("test", "development"):
            raise ValueError("Offer Ladder requires a test/development gatekeeper")
        route = req.route or profile["payment_provider"]
        if route == "solana_devnet":
            pay = cfg.solana_adapter_url.rstrip("/")
        payment_profile = await call("GET", f"{pay}/v1/profile")
        if any(route not in source.get("enabled_payment_providers", [source.get("payment_provider")])
               for source in (profile, payment_profile)):
            raise ValueError("Selected payment provider is not enabled by both sandbox services")
        record = await call("GET", f"{guard}/v1/mandates/{urlquote(req.mandate_id, safe='')}")
        grant = record["mandate"]
        if record["status"] != "active" or req.cap_minor > grant["max_order_minor"]:
            raise ValueError("An active mandate covering this cap is required")
        offers = await test_catalog(agent)
        target = next((o for o in offers if o.attributes.get("model_id") == req.model_id), None)
        if target is None:
            raise ValueError("Exact model was not found in the test catalog")
        capacity = target.attributes.get("capacity_gb", 0)
        sequence = [
            o
            for o in offers
            if o.attributes.get("model_id") == req.model_id
            or (
                o.attributes.get("form_factor") == target.attributes.get("form_factor")
                and capacity * 0.45 <= o.attributes.get("capacity_gb", 0) <= capacity * 0.55
            )
        ]
        sequence.sort(key=lambda o: (-o.total_minor, o.merchant_id, o.sku))
        deadline = today() + timedelta(days=1)
        yield {
            "type": "started",
            "order_id": order_id,
            "deadline": str(deadline),
            "model": target.name,
            "count": len(sequence),
            "test_data": True,
        }
        for index, arrival in enumerate(sequence):
            await asyncio.sleep(cfg.offer_ladder_arrival_seconds)
            offer = await agent._merchant.get_product_details(
                merchant_id=arrival.merchant_id, sku=arrival.sku
            )
            verdict = await agent._screener.screen_offer(offer)
            checks = rule_checks(
                offer,
                model_id=req.model_id,
                cap_minor=req.cap_minor,
                deadline=deadline,
                grant=grant,
                route=route,
                safe=verdict.allowed,
            )
            quote = None
            if checks["in_stock"] and verdict.allowed:
                try:
                    quote = await agent._merchant.create_quote(
                        merchant_id=offer.merchant_id,
                        items=[QuoteRequestItem(sku=offer.sku, quantity=1)],
                    )
                    checks["quote_valid"] = (
                        quote.status == "valid"
                        and quote.total_minor == offer.total_minor
                        and quote.delivery_minor == offer.delivery_minor
                    )
                    checks["delivery_by_deadline"] = (
                        quote.delivery_date is not None and quote.delivery_date <= deadline
                    )
                except (ValueError, RuntimeError):
                    checks["quote_valid"] = False
            else:
                checks["quote_valid"] = False
            days = offer.attributes.get("delivery_days")
            yield {
                "type": "offer",
                "index": index,
                "offer": offer.model_dump(exclude={"untrusted_content"}),
                "delivery_date": str(today() + timedelta(days=days))
                if type(days) is int and days >= 0
                else None,
                "checks": checks,
                "quote_id": quote.quote_id if quote else None,
                "qualifies": all(checks.values()),
            }
            if not all(checks.values()):
                continue
            # Check stock/price/expiry again via MCP, then independently re-screen metadata.
            refreshed = await agent._merchant.refresh_quote(quote_id=quote.quote_id)
            current = await agent._merchant.get_product_details(
                merchant_id=offer.merchant_id, sku=offer.sku
            )
            profile = await agent._merchant.get_merchant_profile(merchant_id=offer.merchant_id)
            screened = await screen_merchant_profile(profile, agent._screener)
            screened_offer = await agent._screener.screen_offer(current)
            final = rule_checks(
                current,
                model_id=req.model_id,
                cap_minor=req.cap_minor,
                deadline=deadline,
                grant=grant,
                route=route,
                safe=screened.allowed and screened_offer.allowed,
            )
            if (
                refreshed.status != "valid"
                or refreshed.quote.quote_digest != quote.quote_digest
                or current.total_minor != quote.total_minor
                or not all(final.values())
            ):
                yield {
                    "type": "recheck_failed",
                    "quote_id": quote.quote_id,
                    "message": "Offer changed or failed recheck; no payment attempted.",
                }
                continue
            if not (
                route in {"stripe", "solana_devnet"}
                and payment_profile.get("autopay_enabled") is True
                and payment_profile.get("mode") == "sandbox"
                and route in payment_profile.get("autopay_providers", [payment_profile.get("payment_provider")])
            ):
                yield {
                    "type": "unavailable",
                    "message": (
                        "Qualifying offer found. No-click sandbox payment requires "
                        "a ready Stripe test or Solana Devnet adapter. No payment attempted."
                    ),
                    "payment_calls": 0,
                }
                return
            intent = dict(
                order_id=order_id,
                mandate_id=grant["mandate_id"],
                mandate_version=grant["version"],
                agent_id=grant["agent_id"],
                quote_id=quote.quote_id,
                quote_digest=quote.quote_digest,
                merchant_id=quote.merchant_id,
                seller_tax_id=quote.seller_tax_id,
                seller_vat_registered=quote.seller_vat_registered,
                route=route,
                currency="GEL",
                items=[i.model_dump() for i in quote.items],
                delivery_minor=quote.delivery_minor,
                total_minor=quote.total_minor,
                delivery_date=quote.delivery_date.isoformat() if quote.delivery_date else None,
                deliver_by=deadline.isoformat(),
                quote_expires_at=quote.quote_expires_at.isoformat(),
            )
            decision = await call("POST", f"{guard}/v1/decisions", intent)
            if decision["status"] != "authorized" or decision["outcome"] != "allow":
                yield {"type": "guard_refused", "decision": decision, "payment_calls": 0}
                return
            yield {
                "type": "paying",
                "quote_id": quote.quote_id,
                "order_id": order_id,
                "intent": intent,
                "decision": decision,
            }
            payment_calls = 1
            await call("POST", f"{guard}/v1/orders/{order_id}/checkout")
            for _ in range(5):
                decision = await call("POST", f"{guard}/v1/orders/{order_id}/reconcile")
                stored = await call("GET", f"{pay}/v1/orders/{order_id}")
                if stored["status"] in ("paid", "declined", "refunded", "expired"):
                    break
                await asyncio.sleep(1)
            verified = (
                stored["status"] == "paid"
                and decision["status"] == "paid"
                and stored["order"]["total_minor"] == quote.total_minor
                and stored["order"]["merchant_id"] == quote.merchant_id
                and stored["order"]["currency"] == "GEL"
                and stored["order"]["route"] == route
                and bool(stored["provider_reference"])
            )
            yield {
                "type": "receipt" if verified else "payment_unconfirmed",
                "receipt": stored,
                "payment_calls": payment_calls,
                "verified": verified,
            }
            return
        yield {"type": "no_qualifying_offer", "payment_calls": 0}
    except Exception as exc:
        # Do not leak upstream payloads/credentials. The stable order ID permits reconciliation.
        yield {
            "type": "error",
            "order_id": order_id,
            "payment_calls": payment_calls,
            "message": (
                f"Offer Ladder stopped ({type(exc).__name__}). "
                "Reconcile this order before retrying payment."
            ),
        }
