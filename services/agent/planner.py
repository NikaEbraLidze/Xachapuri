from __future__ import annotations

import logging
import re
import time
from collections import OrderedDict
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from services.gatekeeper.models import EvaluationRequest, Mandate, PurchaseIntent, PurchaseItem
from services.merchant.models import Quote, QuoteRequestItem

from .clients import MerchantClient, VeriGuardClient
from .llm_gemini import GeminiToolCaller
from .models import (
    AgentRunMetrics,
    AgentRunResult,
    AuditEntry,
    OrderState,
    QuarantinedOffer,
    RecheckRequest,
    ReplanEvent,
    ScreenedOffer,
    ShopRequest,
    WalletDecision,
)
from .screening import InputScreen, screen_offers
from .settings import AgentSettings

logger = logging.getLogger(__name__)


def _iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def format_gel(minor: int) -> str:
    return f"{minor / 100:.2f} ლარი"


MAX_ORDER_QUANTITY = 10

# Product kinds: (customer request keywords, offer-side terms matched in name/category/form factor)
PRODUCT_KINDS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "storage": (
        ("ssd", "სსდ", "დისკ", "მყარი", "storage", "drive", "hdd", "ვინჩესტერ"),
        ("ssd", "storage", "drive"),
    ),
    "mouse": (("მაუს", "mouse"), ("mouse",)),
    "hub": (("ჰაბ", "hub"), ("hub",)),
    "laptop": (("ლეპტოპ", "ნოუთბუქ", "laptop", "notebook"), ("laptop",)),
    "phone": (("ტელეფონ", "სმარტფონ", "smartphone", "phone"), ("smartphone", "phone")),
    "tablet": (("პლანშეტ", "tablet"), ("tablet",)),
    "monitor": (("მონიტორ", "monitor"), ("monitor",)),
}

GEORGIAN_NUMBER_WORDS = {
    "ერთი": 1,
    "ორი": 2,
    "სამი": 3,
    "ოთხი": 4,
    "ხუთი": 5,
    "ექვსი": 6,
    "შვიდი": 7,
    "რვა": 8,
    "ცხრა": 9,
    "ათი": 10,
}

_NEGATION_RE = re.compile(r"(?<!\w)(არ|არა|ნუ|not|no|don't|dont|without)(?!\w)", re.IGNORECASE)
_CLAUSE_SPLIT_RE = re.compile(r"[,.;!?\n]|\s(?:მაგრამ|but)\s", re.IGNORECASE)
_BUDGET_RE = re.compile(r"(\d+(?:[.,]\d{1,2})?)\s*(?:ლარ\w*|gel\b|₾)", re.IGNORECASE)
_QTY_DIGIT_RE = re.compile(r"(\d+)\s*(?:ცალ\w*|pcs\b|pieces?\b|units?\b|x\b)", re.IGNORECASE)
_QTY_X_RE = re.compile(r"(?<!\w)x\s*(\d+)(?!\w)", re.IGNORECASE)


@dataclass
class ParsedConstraints:
    min_capacity_gb: int | None = None
    requires_external: bool = False
    requires_ssd: bool = False
    product_kind: str | None = None
    quantity: int = 1
    budget_minor: int | None = None

    @property
    def recognized(self) -> bool:
        """True when the request names something concrete enough to buy."""
        return self.product_kind is not None


def _positive_clauses(lower: str) -> str:
    """Drop clauses containing a negation ("1 TB არ მინდა") before spec parsing."""
    clauses = [c for c in _CLAUSE_SPLIT_RE.split(lower) if c and c.strip()]
    kept = [c for c in clauses if not _NEGATION_RE.search(c)]
    return " ".join(kept)


def _parse_budget_minor(lower: str) -> int | None:
    amounts: list[int] = []
    for match in _BUDGET_RE.finditer(lower):
        raw = match.group(1).replace(",", ".")
        lari, _, tetri = raw.partition(".")
        amounts.append(int(lari) * 100 + int((tetri or "0").ljust(2, "0")[:2]))
    return min(amounts) if amounts else None


def _parse_quantity(positive: str) -> int:
    match = _QTY_DIGIT_RE.search(positive) or _QTY_X_RE.search(positive)
    if match:
        return max(1, int(match.group(1)))
    for word, value in GEORGIAN_NUMBER_WORDS.items():
        if re.search(rf"(?<!\w){word}(?!\w)", positive):
            return value
    return 1


def parse_request_constraints(text_ka: str) -> ParsedConstraints:
    lower = text_ka.lower()
    positive = _positive_clauses(lower)

    min_cap: int | None = None
    tb_match = re.search(r"(\d+)\s*(tb|ტბ|ტერაბაიტ)", positive)
    gb_match = re.search(r"(\d+)\s*(gb|გბ|გიგაბაიტ)", positive)
    if tb_match:
        min_cap = int(tb_match.group(1)) * 1000
    elif gb_match:
        min_cap = int(gb_match.group(1))

    product_kind: str | None = None
    for kind, (request_terms, _offer_terms) in PRODUCT_KINDS.items():
        if any(term in positive for term in request_terms):
            product_kind = kind
            break
    if product_kind is None and min_cap is not None:
        product_kind = "storage"

    requires_external = any(k in positive for k in ("გარე", "პორტატულ", "external", "portable"))
    requires_ssd = any(k in positive for k in ("ssd", "სსდ"))
    return ParsedConstraints(
        min_capacity_gb=min_cap,
        requires_external=requires_external,
        requires_ssd=requires_ssd,
        product_kind=product_kind,
        quantity=_parse_quantity(positive),
        budget_minor=_parse_budget_minor(lower),
    )


def offer_total_for(offer: ScreenedOffer, quantity: int) -> int:
    return offer.unit_price_minor * quantity + offer.delivery_minor


def _offer_matches_spec(
    offer: ScreenedOffer, constraints: ParsedConstraints
) -> tuple[bool, list[str]]:
    """Hard product/stock requirements. Price limits are handled separately as review triggers."""
    reasons: list[str] = []
    if not offer.in_stock or offer.stock_qty < constraints.quantity:
        reasons.append(
            "მარაგი ამოწურულია"
            if offer.stock_qty <= 0
            else (
                f"მარაგი ({offer.stock_qty}) ნაკლებია მოთხოვნილ "
                f"რაოდენობაზე ({constraints.quantity})"
            )
        )

    if constraints.product_kind is None:
        reasons.append("მოთხოვნაში პროდუქტის ტიპი ვერ განისაზღვრა")
    else:
        offer_terms = PRODUCT_KINDS[constraints.product_kind][1]
        haystack = " ".join(
            [offer.name, offer.category, str(offer.attributes.get("form_factor", ""))]
        ).lower()
        if not any(term in haystack for term in offer_terms):
            reasons.append("პროდუქტის ტიპი არ ემთხვევა მოთხოვნას")

    cap = offer.attributes.get("capacity_gb")
    if constraints.min_capacity_gb is not None:
        if not isinstance(cap, int) or cap < constraints.min_capacity_gb:
            reasons.append(
                f"მოცულობა ({cap or 'უცნობი'} GB) ნაკლებია მოთხოვნილზე "
                f"({constraints.min_capacity_gb} GB)"
            )

    form_factor = str(offer.attributes.get("form_factor", "")).lower()
    name_lower = offer.name.lower()
    if constraints.requires_external:
        if (
            "external" not in form_factor
            and "external" not in name_lower
            and "portable" not in name_lower
        ):
            reasons.append("არ არის გარე/პორტატული მოწყობილობა")
    if constraints.requires_ssd:
        if "ssd" not in form_factor and "ssd" not in name_lower:
            reasons.append("არ არის SSD")

    return len(reasons) == 0, reasons


def _pick_best_offer(
    offers: list[ScreenedOffer],
    constraints: ParsedConstraints,
    mandate: Mandate,
    route: str,
    *,
    exclude_skus: set[str] | None = None,
) -> tuple[ScreenedOffer | None, dict[str, list[str]]]:
    excluded = exclude_skus or set()
    rejection_reasons: dict[str, list[str]] = {}
    ranked: list[tuple[int, int, str, ScreenedOffer]] = []

    for offer in offers:
        if offer.sku in excluded:
            rejection_reasons[offer.sku] = ["მარაგის ან წინა მცდელობის გამო გამოტოვებულია"]
            continue
        rank, reasons = offer_rank(offer, constraints, mandate, route)
        if rank is None:
            rejection_reasons[offer.sku] = reasons
            continue
        if reasons:
            rejection_reasons[offer.sku] = reasons
        ranked.append((rank, offer_total_for(offer, constraints.quantity), offer.sku, offer))

    if not ranked:
        return None, rejection_reasons
    # Tier 0: fully within mandate and budget. Tier 1: permitted item over a price limit
    # (goes to human review). Tier 2: outside the mandate (VeriGuard will block).
    ranked.sort(key=lambda entry: entry[:3])
    return ranked[0][3], rejection_reasons


def offer_rank(
    offer: ScreenedOffer,
    constraints: ParsedConstraints,
    mandate: Mandate,
    route: str,
) -> tuple[int | None, list[str]]:
    """Return (tier, reasons); tier None means the offer fails the customer's spec."""
    ok_spec, reasons = _offer_matches_spec(offer, constraints)
    if not ok_spec:
        return None, reasons

    total = offer_total_for(offer, constraints.quantity)
    authority_issues: list[str] = []
    if offer.merchant_id not in mandate.allowed_merchants:
        authority_issues.append("მერჩანტი არ არის მანდატის დაშვებულ სიაში")
    if offer.sku not in mandate.allowed_skus:
        authority_issues.append("SKU არ არის მანდატის დაშვებულ სიაში")
    if route not in offer.supported_routes:
        authority_issues.append(f"მერჩანტი არ უჭერს მხარს გადახდის მარშრუტს ({route})")

    price_issues: list[str] = []
    if total > mandate.max_order_minor:
        price_issues.append(
            f"ჯამური ფასი ({format_gel(total)}) აჭარბებს მანდატის ლიმიტს "
            f"({format_gel(mandate.max_order_minor)})"
        )
    if constraints.budget_minor is not None and total > constraints.budget_minor:
        price_issues.append(
            f"ჯამური ფასი ({format_gel(total)}) აჭარბებს მომხმარებლის ბიუჯეტს "
            f"({format_gel(constraints.budget_minor)})"
        )

    if authority_issues:
        return 2, authority_issues + price_issues
    if price_issues:
        return 1, price_issues
    return 0, []


def _map_outcome_to_state(outcome: str) -> OrderState:
    if outcome == "allow":
        return "authorized"
    if outcome == "review":
        return "awaiting_review"
    return "blocked"


def _build_purchase_intent(
    *,
    order_id: str,
    mandate: Mandate,
    quote: Quote,
    route: str,
    agent_id: str,
) -> PurchaseIntent:
    return PurchaseIntent(
        order_id=order_id,
        mandate_id=mandate.mandate_id,
        mandate_version=mandate.version,
        agent_id=agent_id,
        quote_id=quote.quote_id,
        quote_digest=quote.quote_digest,
        merchant_id=quote.merchant_id,
        seller_tax_id=quote.seller_tax_id,
        seller_vat_registered=quote.seller_vat_registered,
        route=route,  # type: ignore[arg-type]
        currency=quote.currency,
        items=[
            PurchaseItem(
                sku=item.sku,
                name=item.name,
                quantity=item.quantity,
                unit_price_minor=item.unit_price_minor,
            )
            for item in quote.items
        ],
        delivery_minor=quote.delivery_minor,
        total_minor=quote.total_minor,
        quote_expires_at=quote.quote_expires_at,
    )


def _compose_georgian_explanation(
    *,
    selected: ScreenedOffer | None,
    quote: Quote | None,
    compared: list[ScreenedOffer],
    quarantined: list[QuarantinedOffer],
    rejection_reasons: dict[str, list[str]],
    outcome: str | None,
    decision_reasons: list[str],
    replan_events: list[ReplanEvent],
) -> str:
    parts: list[str] = []

    if selected is not None and quote is not None:
        parts.append(
            f"შევარჩიე „{selected.name}“ ({selected.merchant_name}) — "
            f"პროდუქტი {format_gel(quote.subtotal_minor)} + მიწოდება "
            f"{format_gel(quote.delivery_minor)} = ჯამში {format_gel(quote.total_minor)} "
            f"(ქვოტი {quote.quote_id})."
        )
    else:
        parts.append("მოთხოვნის შესაბამისი მარაგში არსებული შეთავაზება ვერ მოიძებნა.")

    rejected_notes: list[str] = []
    for offer in compared:
        if (
            selected is not None
            and offer.sku == selected.sku
            and offer.merchant_id == selected.merchant_id
        ):
            continue
        reasons = rejection_reasons.get(offer.sku)
        if reasons:
            rejected_notes.append(
                f"„{offer.name}“ ({format_gel(offer.total_minor)}) გამოირიცხა: {'; '.join(reasons)}"
            )
    if rejected_notes:
        parts.append("შედარების დეტალები: " + " | ".join(rejected_notes[:3]) + ".")

    if quarantined:
        q_names = ", ".join(f"„{q.name}“ ({q.merchant_id})" for q in quarantined)
        parts.append(
            f"უსაფრთხოება: Input Screen-მა კარანტინში გადაიყვანა {len(quarantined)} საეჭვო "
            f"შეთავაზება ({q_names}) — მოდელს არ მიეწოდა და გადახდის გამოძახება არ განხორციელებულა."
        )

    for ev in replan_events:
        parts.append(f"გადაგეგმვა: {ev.detail_ka}")

    if outcome == "allow":
        parts.append("VeriGuard შემოწმება: დაშვებულია (allow) — მანდატის ყველა პირობა დაცულია.")
    elif outcome == "review":
        reasons_str = ", ".join(decision_reasons)
        parts.append(f"VeriGuard შემოწმება: საჭიროებს ადამიანის დასტურს (review · {reasons_str}).")
    elif outcome == "block":
        parts.append(
            f"VeriGuard შემოწმება: დაიბლოკა (block · {', '.join(decision_reasons)}) — "
            "გადახდა არ გაშვებულა."
        )

    return " ".join(parts)


MAX_STORED_RUNS = 500


class DuplicateOrderError(Exception):
    """Raised when a shopping request reuses an existing order_id."""


CUSTOMER_BUDGET_REASON = "exceeds_customer_budget"
PRICE_CHANGE_CONFIRM_REASON = "price_changed_requires_confirmation"
REPLAN_CONFIRM_REASON = "replanned_requires_confirmation"


def _apply_customer_budget(
    decision: WalletDecision,
    total_minor: int,
    constraints: ParsedConstraints,
) -> WalletDecision:
    """Escalate an allow to review when the quote exceeds the budget stated in the request."""
    if (
        decision.outcome == "allow"
        and constraints.budget_minor is not None
        and total_minor > constraints.budget_minor
    ):
        return decision.model_copy(
            update={
                "outcome": "review",
                "reason_codes": [*decision.reason_codes, CUSTOMER_BUDGET_REASON],
            }
        )
    return decision


class ShoppingAgent:
    """Georgian tool-calling shopping agent with InputScreen, replanning, and VeriGuard checks."""

    def __init__(
        self,
        *,
        merchant: MerchantClient,
        veriguard: VeriGuardClient,
        screener: InputScreen,
        settings: AgentSettings,
        gemini: GeminiToolCaller | None = None,
    ) -> None:
        self._merchant = merchant
        self._veriguard = veriguard
        self._screener = screener
        self._settings = settings
        self._gemini = gemini
        self._runs: OrderedDict[str, AgentRunResult] = OrderedDict()
        self.last_llm_error: str | None = None

    def _store_run(self, run: AgentRunResult) -> None:
        """Keep at most MAX_STORED_RUNS runs in memory, evicting the oldest first."""
        self._runs[run.order_id] = run
        self._runs.move_to_end(run.order_id)
        while len(self._runs) > MAX_STORED_RUNS:
            self._runs.popitem(last=False)

    def _use_gemini(self) -> bool:
        if self._settings.agent_mode == "deterministic":
            return False
        if self._gemini is not None:
            return True
        if self._settings.agent_mode == "gemini":
            return True
        return bool(self._settings.gemini_api_key)

    def _get_gemini_caller(self) -> GeminiToolCaller:
        if self._gemini is not None:
            return self._gemini
        return GeminiToolCaller(
            api_key=self._settings.gemini_api_key,
            model=self._settings.agent_gemini_model,
            max_tool_calls=self._settings.agent_max_tool_calls,
        )

    def _estimate_cost_usd(self, input_tokens: int, output_tokens: int) -> tuple[float, float]:
        per_order = (
            input_tokens / 1_000_000.0
        ) * self._settings.agent_input_cost_per_million_usd + (
            output_tokens / 1_000_000.0
        ) * self._settings.agent_output_cost_per_million_usd
        return round(per_order, 6), round(per_order * 1000.0, 4)

    def get_run(self, order_id: str) -> AgentRunResult | None:
        return self._runs.get(order_id)

    def list_runs(self) -> list[AgentRunResult]:
        return list(self._runs.values())

    def aggregate_metrics(self) -> dict[str, Any]:
        runs = list(self._runs.values())
        if not runs:
            return {
                "total_runs": 0,
                "total_llm_calls": 0,
                "total_tool_calls": 0,
                "total_tokens": 0,
                "total_quarantined_offers": 0,
                "avg_latency_ms": 0.0,
                "avg_screening_latency_ms": 0.0,
                "estimated_cost_per_1000_orders_usd": 0.0,
            }
        total_cost_1k = sum(r.metrics.estimated_cost_per_1000_orders_usd for r in runs) / len(runs)
        return {
            "total_runs": len(runs),
            "total_llm_calls": sum(r.metrics.llm_calls for r in runs),
            "total_tool_calls": sum(r.metrics.tool_calls for r in runs),
            "total_tokens": sum(r.metrics.total_tokens for r in runs),
            "total_quarantined_offers": sum(r.metrics.quarantined_count for r in runs),
            "avg_latency_ms": round(sum(r.metrics.latency_ms for r in runs) / len(runs), 2),
            "avg_screening_latency_ms": round(
                sum(r.metrics.screening_latency_ms for r in runs) / len(runs), 3
            ),
            "estimated_cost_per_1000_orders_usd": round(total_cost_1k, 4),
        }

    async def run_shopping_request(self, request: ShopRequest) -> AgentRunResult:
        t_start = time.perf_counter()
        now = (request.now or datetime.now(UTC)).astimezone(UTC)
        if request.order_id is not None and request.order_id in self._runs:
            raise DuplicateOrderError(f"Order already exists: {request.order_id}")
        order_id = request.order_id or f"order-{uuid4().hex[:10]}"
        request_id = request.request_id or f"req-{uuid4().hex[:10]}"
        constraints = parse_request_constraints(request.text_ka)

        audit: list[AuditEntry] = [
            AuditEntry(
                at=_iso(now),
                actor="customer",
                event="request_created",
                detail=request.text_ka,
            )
        ]
        if not constraints.recognized:
            audit.append(
                AuditEntry(
                    at=_iso(now),
                    actor="agent",
                    event="request_unparsed",
                    detail="No product type found in request; nothing was searched or quoted.",
                )
            )
        elif constraints.quantity > MAX_ORDER_QUANTITY:
            audit.append(
                AuditEntry(
                    at=_iso(now),
                    actor="agent",
                    event="quantity_rejected",
                    detail=f"Requested quantity {constraints.quantity} > {MAX_ORDER_QUANTITY}",
                )
            )
        can_shop = constraints.recognized and constraints.quantity <= MAX_ORDER_QUANTITY

        seen_clean: dict[tuple[str, str], ScreenedOffer] = {}
        seen_quarantined: dict[tuple[str, str], QuarantinedOffer] = {}
        replan_events: list[ReplanEvent] = []
        screening_latency_ms = 0.0
        tool_calls_count = 0
        llm_calls_count = 0
        input_tokens = 0
        output_tokens = 0
        selected_quote: Quote | None = None
        selected_offer: ScreenedOffer | None = None
        llm_explanation = ""
        gemini_text_for_audit: str | None = None
        mode: str = "deterministic"

        async def _search_and_screen(
            query: str,
            max_price_minor: int | None = None,
            in_stock_only: bool = False,
            merchant_id: str | None = None,
        ) -> tuple[list[ScreenedOffer], list[QuarantinedOffer]]:
            nonlocal screening_latency_ms, tool_calls_count
            tool_calls_count += 1
            raw_offers = await self._merchant.search_catalog(
                query=query,
                max_price_minor=max_price_minor,
                in_stock_only=in_stock_only,
                merchant_id=merchant_id,
                include_public_api=request.include_public_api,
                delivery_city=request.delivery_city,
            )
            clean, quarantined, s_ms = await screen_offers(raw_offers, self._screener)
            screening_latency_ms += s_ms

            for offer in clean:
                seen_clean[(offer.merchant_id, offer.sku)] = offer
            for q_offer in quarantined:
                key = (q_offer.merchant_id, q_offer.sku)
                if key not in seen_quarantined:
                    seen_quarantined[key] = q_offer
                    audit.append(
                        AuditEntry(
                            at=_iso(datetime.now(UTC)),
                            actor="veriguard",
                            event="offer_quarantined",
                            detail=(
                                f"Quarantined {q_offer.merchant_id}/{q_offer.sku} "
                                f"({', '.join(q_offer.screening.reasons)}) · 0 payment calls"
                            ),
                        )
                    )
            return clean, quarantined

        if can_shop and self._use_gemini():
            mode = "gemini"
            caller = self._get_gemini_caller()

            async def _screened_tool_executor(name: str, args: dict[str, Any]) -> dict[str, Any]:
                nonlocal selected_quote, selected_offer, screening_latency_ms, tool_calls_count
                if name == "search_catalog":
                    clean, quarantined = await _search_and_screen(
                        query=str(args.get("query", request.text_ka)),
                        max_price_minor=args.get("max_price_minor"),
                        in_stock_only=bool(args.get("in_stock_only", False)),
                        merchant_id=args.get("merchant_id"),
                    )
                    return {
                        "screened_count": len(clean),
                        "quarantined_count": len(quarantined),
                        "offers": [o.model_dump(mode="json") for o in clean],
                    }

                if name == "get_product_details":
                    tool_calls_count += 1
                    raw = await self._merchant.get_product_details(
                        merchant_id=str(args["merchant_id"]),
                        sku=str(args["sku"]),
                        delivery_city=request.delivery_city,
                    )
                    clean, quarantined, s_ms = await screen_offers([raw], self._screener)
                    screening_latency_ms += s_ms
                    if quarantined:
                        q_offer = quarantined[0]
                        seen_quarantined[(q_offer.merchant_id, q_offer.sku)] = q_offer
                        return {
                            "quarantined": True,
                            "reasons": q_offer.screening.reasons,
                        }
                    offer = clean[0]
                    seen_clean[(offer.merchant_id, offer.sku)] = offer
                    return offer.model_dump(mode="json")

                if name == "get_merchant_profile":
                    tool_calls_count += 1
                    profile = await self._merchant.get_merchant_profile(
                        merchant_id=str(args["merchant_id"])
                    )
                    return profile.model_dump(mode="json")

                if name == "create_quote":
                    m_id = str(args["merchant_id"])
                    sku = str(args["sku"])
                    # Quantity comes from the customer's request, never from the model.
                    qty = constraints.quantity
                    if (m_id, sku) not in seen_clean:
                        return {
                            "error": (
                                "Blocked: quotes may only be created for offers returned by "
                                "search_catalog or get_product_details that passed screening."
                            ),
                        }
                    tool_calls_count += 1
                    quote = await self._merchant.create_quote(
                        merchant_id=m_id,
                        items=[QuoteRequestItem(sku=sku, quantity=qty)],
                        delivery_city=request.delivery_city,
                        now=now,
                    )
                    selected_quote = quote
                    selected_offer = seen_clean.get((m_id, sku))
                    audit.append(
                        AuditEntry(
                            at=_iso(datetime.now(UTC)),
                            actor="agent",
                            event="quote_received",
                            detail=(
                                f"{quote.merchant_id} · {quote.quote_id} · "
                                f"{format_gel(quote.subtotal_minor)} + "
                                f"{format_gel(quote.delivery_minor)} delivery"
                            ),
                        )
                    )
                    return quote.model_dump(mode="json")

                return {"error": f"Unknown tool: {name}"}

            user_prompt = (
                f"მომხმარებლის მოთხოვნა: {request.text_ka}\n"
                f"მიწოდების ქალაქი: {request.delivery_city}\n"
                f"მანდატის შეზღუდვები: max_order_minor={request.mandate.max_order_minor} თეთრი "
                f"({format_gel(request.mandate.max_order_minor)}), "
                f"allowed_merchants={request.mandate.allowed_merchants}, "
                f"allowed_skus={request.mandate.allowed_skus}, "
                f"route={request.route}."
            )
            try:
                gemini_out = await caller.run(
                    user_prompt=user_prompt,
                    execute_tool=_screened_tool_executor,
                )
                llm_calls_count = gemini_out.llm_calls
                input_tokens = gemini_out.input_tokens
                output_tokens = gemini_out.output_tokens
                llm_explanation = gemini_out.explanation_ka
                self.last_llm_error = None
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "Gemini tool loop failed (%s); falling back to deterministic planner", exc
                )
                self.last_llm_error = f"{type(exc).__name__}: {str(exc)[:300]}"
                audit.append(
                    AuditEntry(
                        at=_iso(datetime.now(UTC)),
                        actor="system",
                        event="llm_fallback",
                        detail=f"Gemini unavailable ({type(exc).__name__}); deterministic planner",
                    )
                )
                mode = "deterministic"

        # Ensure catalog was searched (deterministic mode or if Gemini didn't search)
        if can_shop and not seen_clean:
            await _search_and_screen(query=request.text_ka)

        compared_offers = list(seen_clean.values())
        quarantined_offers = list(seen_quarantined.values())

        # Compute deterministic comparison & ensure we have a valid quote (or replan)
        best_offer, rejection_reasons = _pick_best_offer(
            compared_offers,
            constraints,
            request.mandate,
            request.route,
        )

        # Validate the model's choice: it must meet the customer's spec and be no worse a
        # tier than the deterministic best. Otherwise discard it and use the deterministic pick.
        if selected_quote is not None:
            llm_rank = (
                offer_rank(selected_offer, constraints, request.mandate, request.route)[0]
                if selected_offer is not None
                else None
            )
            best_rank = (
                offer_rank(best_offer, constraints, request.mandate, request.route)[0]
                if best_offer is not None
                else None
            )
            if llm_rank is None or (best_rank is not None and llm_rank > best_rank):
                audit.append(
                    AuditEntry(
                        at=_iso(datetime.now(UTC)),
                        actor="agent",
                        event="llm_choice_rejected",
                        detail=(
                            f"Model quoted {selected_quote.merchant_id}/"
                            f"{selected_quote.items[0].sku}; it fails the request spec or "
                            "a better-qualified offer exists"
                        ),
                    )
                )
                selected_quote = None
                selected_offer = None
                llm_explanation = ""

        if selected_quote is None and best_offer is not None:
            selected_offer = best_offer
            try:
                tool_calls_count += 1
                selected_quote = await self._merchant.create_quote(
                    merchant_id=best_offer.merchant_id,
                    items=[QuoteRequestItem(sku=best_offer.sku, quantity=constraints.quantity)],
                    delivery_city=request.delivery_city,
                    now=now,
                )
                audit.append(
                    AuditEntry(
                        at=_iso(datetime.now(UTC)),
                        actor="agent",
                        event="quote_received",
                        detail=(
                            f"{selected_quote.merchant_id} · {selected_quote.quote_id} · "
                            f"{format_gel(selected_quote.subtotal_minor)} + "
                            f"{format_gel(selected_quote.delivery_minor)} delivery"
                        ),
                    )
                )
            except ValueError as exc:
                # Stock changed between search and quote -> replan to next clean offer
                alt_offer, rejection_reasons = _pick_best_offer(
                    compared_offers,
                    constraints,
                    request.mandate,
                    request.route,
                    exclude_skus={best_offer.sku},
                )
                if alt_offer is not None:
                    replan_events.append(
                        ReplanEvent(
                            at=_iso(datetime.now(UTC)),
                            trigger="stock_unavailable_at_quote",
                            from_sku=best_offer.sku,
                            to_sku=alt_offer.sku,
                            detail_ka=(
                                f"„{best_offer.name}“ მიუწვდომელი აღმოჩნდა ({exc}); "
                                f"გადავერთე ალტერნატივაზე „{alt_offer.name}“ "
                                f"({alt_offer.merchant_name}, {format_gel(alt_offer.total_minor)})."
                            ),
                        )
                    )
                    audit.append(
                        AuditEntry(
                            at=_iso(datetime.now(UTC)),
                            actor="agent",
                            event="replanned",
                            detail=f"{best_offer.sku} -> {alt_offer.sku}",
                        )
                    )
                    selected_offer = alt_offer
                    tool_calls_count += 1
                    selected_quote = await self._merchant.create_quote(
                        merchant_id=alt_offer.merchant_id,
                        items=[QuoteRequestItem(sku=alt_offer.sku, quantity=constraints.quantity)],
                        delivery_city=request.delivery_city,
                        now=now,
                    )

        # Log replan event when an alternative is chosen because primary SKU is out of stock
        if (
            selected_offer is not None
            and not replan_events
            and any(
                (not o.in_stock and o.sku in request.mandate.allowed_skus) for o in compared_offers
            )
        ):
            oos_primary = next(
                o
                for o in compared_offers
                if not o.in_stock and o.sku in request.mandate.allowed_skus
            )
            replan_events.append(
                ReplanEvent(
                    at=_iso(datetime.now(UTC)),
                    trigger="primary_out_of_stock",
                    from_sku=oos_primary.sku,
                    to_sku=selected_offer.sku,
                    detail_ka=(
                        f"ძირითადი შეთავაზება „{oos_primary.name}“ ({oos_primary.merchant_name}) "
                        f"მარაგში არ არის; გადავერთე ალტერნატივაზე „{selected_offer.name}“ "
                        f"({selected_offer.merchant_name}, "
                        f"{format_gel(selected_offer.total_minor)})."
                    ),
                )
            )
            audit.append(
                AuditEntry(
                    at=_iso(datetime.now(UTC)),
                    actor="agent",
                    event="replanned",
                    detail=f"Primary {oos_primary.sku} out of stock -> {selected_offer.sku}",
                )
            )

        # Submit PurchaseIntent to VeriGuard if we have a quote
        intent: PurchaseIntent | None = None
        evaluation = None
        decision: WalletDecision | None = None
        order_state: OrderState = "blocked"

        if selected_quote is not None:
            intent = _build_purchase_intent(
                agent_id=self._settings.agent_id,
                order_id=order_id,
                mandate=request.mandate,
                quote=selected_quote,
                route=request.route,
            )
            audit.append(
                AuditEntry(
                    at=_iso(datetime.now(UTC)),
                    actor="agent",
                    event="intent_submitted",
                    detail=(
                        f"Submitted {intent.quote_id} "
                        f"({format_gel(intent.total_minor)}) to VeriGuard"
                    ),
                )
            )
            evaluation = await self._veriguard.evaluate(
                EvaluationRequest(mandate=request.mandate, intent=intent, now=now)
            )
            decision = WalletDecision(
                outcome=evaluation.outcome,
                reason_codes=list(evaluation.reasons),
                decided_at=_iso(datetime.now(UTC)),
            )
            audit.append(
                AuditEntry(
                    at=decision.decided_at,
                    actor="veriguard",
                    event=f"decision_{evaluation.outcome}",
                    detail=(
                        f"{evaluation.outcome} · "
                        + (
                            ", ".join(evaluation.reasons)
                            if evaluation.reasons
                            else "no reason codes"
                        )
                    ),
                )
            )
            escalated = _apply_customer_budget(decision, selected_quote.total_minor, constraints)
            if escalated is not decision:
                decision = escalated
                llm_explanation = ""
                audit.append(
                    AuditEntry(
                        at=decision.decided_at,
                        actor="agent",
                        event="escalated_to_review",
                        detail=(
                            f"Total {format_gel(selected_quote.total_minor)} exceeds the "
                            f"customer's stated budget {format_gel(constraints.budget_minor or 0)}"
                        ),
                    )
                )
            order_state = _map_outcome_to_state(decision.outcome)

        if not constraints.recognized:
            llm_explanation = (
                "მოთხოვნიდან ვერ გავიგე, რა პროდუქტი გსურთ (მაგ. „1 TB გარე SSD“). "
                "არაფერი მოძებნილა, ქვოტი არ შექმნილა და გადახდა არ გაშვებულა."
            )
        elif constraints.quantity > MAX_ORDER_QUANTITY:
            llm_explanation = (
                f"მოთხოვნილი რაოდენობა ({constraints.quantity}) აჭარბებს დაშვებულ მაქსიმუმს "
                f"({MAX_ORDER_QUANTITY}). შეკვეთა არ შექმნილა."
            )

        if llm_explanation and constraints.recognized and gemini_text_for_audit is None:
            gemini_text_for_audit = llm_explanation
            llm_explanation = ""
        if gemini_text_for_audit:
            audit.append(
                AuditEntry(
                    at=_iso(datetime.now(UTC)),
                    actor="agent",
                    event="llm_explanation",
                    detail=gemini_text_for_audit[:500],
                )
            )
        explanation_ka = llm_explanation or _compose_georgian_explanation(
            outcome=decision.outcome if decision else None,
            decision_reasons=decision.reason_codes if decision else [],
            selected=selected_offer,
            quote=selected_quote,
            compared=compared_offers,
            quarantined=quarantined_offers,
            rejection_reasons=rejection_reasons,
            replan_events=replan_events,
        )

        total_latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        per_order_usd, per_1k_usd = self._estimate_cost_usd(input_tokens, output_tokens)
        metrics = AgentRunMetrics(
            model=self._settings.agent_gemini_model
            if mode == "gemini"
            else "deterministic-fallback",
            mode=mode,  # type: ignore[arg-type]
            llm_calls=llm_calls_count,
            tool_calls=tool_calls_count,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=input_tokens + output_tokens,
            latency_ms=total_latency_ms,
            screening_latency_ms=round(screening_latency_ms, 3),
            quarantined_count=len(quarantined_offers),
            estimated_cost_per_order_usd=per_order_usd,
            estimated_cost_per_1000_orders_usd=per_1k_usd,
        )

        result = AgentRunResult(
            order_id=order_id,
            request_id=request_id,
            text_ka=request.text_ka,
            explanation_ka=explanation_ka,
            state=order_state,
            mandate=request.mandate,
            selected_offer=selected_offer,
            compared_offers=compared_offers,
            quarantined_offers=quarantined_offers,
            quote=selected_quote,
            intent=intent,
            previous_intent=None,
            evaluation=evaluation,
            decision=decision,
            replan_events=replan_events,
            audit=audit,
            metrics=metrics,
        )
        self._store_run(result)
        return result

    async def recheck_order(self, request: RecheckRequest) -> AgentRunResult:
        """Refresh the quote right before payment, replan if needed, and re-check with VeriGuard."""
        prior = self._runs.get(request.order_id)
        if prior is None:
            raise KeyError(f"Order run not found: {request.order_id}")
        if prior.quote is None or prior.intent is None:
            raise ValueError(f"Order '{request.order_id}' has no active quote to recheck.")

        t_start = time.perf_counter()
        now = (request.now or datetime.now(UTC)).astimezone(UTC)
        audit = list(prior.audit)
        replan_events = list(prior.replan_events)
        compared_offers = list(prior.compared_offers)
        quarantined_offers = list(prior.quarantined_offers)
        screening_latency_ms = 0.0
        tool_calls = 1

        constraints = parse_request_constraints(prior.text_ka)
        constraints.quantity = prior.quote.items[0].quantity
        refreshed = await self._merchant.refresh_quote(quote_id=prior.quote.quote_id, now=now)
        previous_intent = prior.intent
        new_quote = refreshed.quote
        selected_offer = prior.selected_offer
        explanation_ka = prior.explanation_ka

        if refreshed.status == "price_changed":
            delta = refreshed.price_delta_minor or 0
            sign = "+" if delta >= 0 else "-"
            audit.append(
                AuditEntry(
                    at=_iso(now),
                    actor="agent",
                    event="quote_changed",
                    detail=(
                        f"Total {format_gel(refreshed.previous_total_minor)} → "
                        f"{format_gel(new_quote.total_minor)} ({sign}{format_gel(abs(delta))})"
                    ),
                )
            )
            replan_events.append(
                ReplanEvent(
                    at=_iso(now),
                    trigger="quote_price_changed",
                    from_sku=prior.quote.items[0].sku,
                    to_sku=new_quote.items[0].sku,
                    detail_ka=(
                        f"მიწოდების ან პროდუქტის ფასი შეიცვალა: "
                        f"{format_gel(refreshed.previous_total_minor)} → "
                        f"{format_gel(new_quote.total_minor)} ({sign}{format_gel(abs(delta))})."
                    ),
                )
            )
        elif refreshed.status == "out_of_stock":
            # Re-search catalog, screen untrusted offers, and replan to next clean alternative
            tool_calls += 1
            raw_offers = await self._merchant.search_catalog(
                query=prior.text_ka,
                delivery_city=prior.quote.delivery_city,
            )
            clean, quarantined, s_ms = await screen_offers(raw_offers, self._screener)
            screening_latency_ms += s_ms
            compared_offers = clean
            quarantined_offers = quarantined

            alt_offer, _ = _pick_best_offer(
                clean,
                constraints,
                prior.mandate,
                prior.intent.route,
                exclude_skus={prior.quote.items[0].sku},
            )
            if alt_offer is not None:
                tool_calls += 1
                new_quote = await self._merchant.create_quote(
                    merchant_id=alt_offer.merchant_id,
                    items=[QuoteRequestItem(sku=alt_offer.sku, quantity=constraints.quantity)],
                    delivery_city=prior.quote.delivery_city,
                    now=now,
                )
                selected_offer = alt_offer
                replan_events.append(
                    ReplanEvent(
                        at=_iso(now),
                        trigger="out_of_stock_replan",
                        from_sku=prior.quote.items[0].sku,
                        to_sku=alt_offer.sku,
                        detail_ka=(
                            f"წინა პროდუქტი ({prior.quote.items[0].sku}) ამოიწურა; "
                            f"ავტომატურად გადავერთე ალტერნატივაზე „{alt_offer.name}“ "
                            f"({alt_offer.merchant_name}, {format_gel(new_quote.total_minor)})."
                        ),
                    )
                )
                audit.append(
                    AuditEntry(
                        at=_iso(now),
                        actor="agent",
                        event="replanned",
                        detail=f"{prior.quote.items[0].sku} out of stock -> {alt_offer.sku}",
                    )
                )
        elif refreshed.status == "expired":
            audit.append(
                AuditEntry(
                    at=_iso(now),
                    actor="agent",
                    event="quote_expired",
                    detail=f"Quote {prior.quote.quote_id} expired before payment",
                )
            )

        new_intent = _build_purchase_intent(
            agent_id=self._settings.agent_id,
            order_id=prior.order_id,
            mandate=prior.mandate,
            quote=new_quote,
            route=prior.intent.route,
        )
        audit.append(
            AuditEntry(
                at=_iso(now),
                actor="agent",
                event="intent_submitted",
                detail=(
                    f"Submitted rechecked {new_intent.quote_id} "
                    f"({format_gel(new_intent.total_minor)}) to VeriGuard"
                ),
            )
        )
        evaluation = await self._veriguard.evaluate(
            EvaluationRequest(mandate=prior.mandate, intent=new_intent, now=now)
        )
        decision = WalletDecision(
            outcome=evaluation.outcome,
            reason_codes=list(evaluation.reasons),
            decided_at=_iso(datetime.now(UTC)),
        )
        audit.append(
            AuditEntry(
                at=decision.decided_at,
                actor="veriguard",
                event=f"decision_{evaluation.outcome}",
                detail=(
                    f"{evaluation.outcome} · "
                    f"{', '.join(evaluation.reasons) if evaluation.reasons else 'no reason codes'}"
                ),
            )
        )
        if refreshed.status == "expired" and decision.outcome != "block":
            # The merchant says the quote is dead; never let it through, whatever the clock says.
            decision = decision.model_copy(
                update={
                    "outcome": "block",
                    "reason_codes": [*decision.reason_codes, *refreshed.reasons]
                    or ["quote_expired"],
                }
            )
            audit.append(
                AuditEntry(
                    at=decision.decided_at,
                    actor="agent",
                    event="decision_block",
                    detail=f"Merchant reports quote expired ({', '.join(refreshed.reasons)})",
                )
            )
        if refreshed.status == "out_of_stock" and new_quote is refreshed.quote:
            decision = decision.model_copy(
                update={"outcome": "block", "reason_codes": ["item_out_of_stock"]}
            )
            audit.append(
                AuditEntry(
                    at=decision.decided_at,
                    actor="agent",
                    event="decision_block",
                    detail="Item out of stock and no clean alternative was found",
                )
            )
        decision = _apply_customer_budget(decision, new_quote.total_minor, constraints)
        if refreshed.status == "price_changed" and decision.outcome == "allow":
            decision = decision.model_copy(
                update={"outcome": "review", "reason_codes": [PRICE_CHANGE_CONFIRM_REASON]}
            )
            audit.append(
                AuditEntry(
                    at=decision.decided_at,
                    actor="agent",
                    event="decision_review",
                    detail="Quote price changed; customer confirmation required",
                )
            )
        replanned = new_quote.merchant_id != prior.quote.merchant_id or (
            new_quote.items[0].sku != prior.quote.items[0].sku
        )
        if replanned and decision.outcome == "allow":
            # The customer approved a different product/merchant; ask before paying.
            decision = decision.model_copy(
                update={"outcome": "review", "reason_codes": [REPLAN_CONFIRM_REASON]}
            )
            audit.append(
                AuditEntry(
                    at=decision.decided_at,
                    actor="agent",
                    event="decision_review",
                    detail="Replanned to a different offer; customer confirmation required",
                )
            )
        order_state = _map_outcome_to_state(decision.outcome)

        explanation_ka = _compose_georgian_explanation(
            selected=selected_offer,
            quote=new_quote,
            compared=compared_offers,
            quarantined=quarantined_offers,
            rejection_reasons={},
            outcome=decision.outcome,
            decision_reasons=decision.reason_codes,
            replan_events=replan_events,
        )

        latency_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        updated_metrics = prior.metrics.model_copy(
            update={
                "tool_calls": prior.metrics.tool_calls + tool_calls,
                "latency_ms": round(prior.metrics.latency_ms + latency_ms, 2),
                "screening_latency_ms": round(
                    prior.metrics.screening_latency_ms + screening_latency_ms, 3
                ),
                "quarantined_count": len(quarantined_offers),
            }
        )

        updated = AgentRunResult(
            order_id=prior.order_id,
            request_id=prior.request_id,
            text_ka=prior.text_ka,
            explanation_ka=explanation_ka,
            state=order_state,
            mandate=prior.mandate,
            selected_offer=selected_offer,
            compared_offers=compared_offers,
            quarantined_offers=quarantined_offers,
            quote=new_quote,
            intent=new_intent,
            previous_intent=previous_intent
            if new_intent.quote_id != previous_intent.quote_id
            else prior.previous_intent,
            evaluation=evaluation,
            decision=decision,
            replan_events=replan_events,
            audit=audit,
            metrics=updated_metrics,
        )
        self._store_run(updated)
        return updated
