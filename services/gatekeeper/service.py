"""VeriGuard: bank-managed mandates, decisions, reservations, review, and checkout handoff.

Money decisions stay deterministic and outside any model. Payment authority is
single-use and bound to one exact quote. The signed token for the payment service is
minted only at checkout, inside VeriGuard, so the shopping agent never holds payable
authority.
"""

import json
import sqlite3
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from pydantic import ValidationError

from contracts.payment_authorization import create_authorization_token
from services.payments.models import AuthorizedOrder, PaymentLineItem

from .models import (
    AuditEvent,
    AuthorizationSummary,
    CheckoutResult,
    DailyUsage,
    Decision,
    FieldVerdict,
    MandateGrant,
    MandateRecord,
    OfferVerdict,
    PurchaseIntent,
    ReservationSummary,
    ReviewRequest,
    ScreeningRequest,
    ScreeningResult,
    ScreenOffer,
)
from .payment_client import PaymentClient, PaymentRejected, PaymentUncertain
from .policy import REVIEW_REASONS, classify, policy_reasons, quote_digest
from .screen import UNAVAILABLE, TextVerdict
from .store import Store, Tx, parse_ts, ts

CHECKOUT_ROUTES = frozenset({"flitt", "stripe", "solana_devnet"})
# Once an order reaches a provider, its quote can no longer be replaced.
SUBMITTED_STATUSES = frozenset(
    {"submitted", "payment_pending", "paid", "declined", "expired", "refunded"}
)
# Payment service status -> (order status, reservation action)
PROVIDER_OUTCOMES = {
    "paid": ("paid", "captured"),
    "declined": ("declined", "released"),
    "expired": ("expired", "released"),
    "refunded": ("refunded", "released"),
}
# The payment token lives at most 90 s, plus 30 s of allowed clock skew. After that, a
# checkout request the payment service never recorded can no longer arrive.
LOST_REQUEST_AFTER = timedelta(seconds=120)


class Screen(Protocol):
    threshold: float
    model_id: str

    def timed_score(self, texts: list[str]) -> tuple[list[TextVerdict], float]: ...


class NotFound(LookupError):
    pass


class Conflict(ValueError):
    pass


class Refused(PermissionError):
    """VeriGuard refused to release payment authority. ``reasons`` lists why."""

    def __init__(self, message: str, reasons: list[str]) -> None:
        super().__init__(message)
        self.reasons = reasons


class PaymentFailed(RuntimeError):
    def __init__(self, message: str, *, uncertain: bool) -> None:
        super().__init__(message)
        self.uncertain = uncertain


class NotConfigured(RuntimeError):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


class VeriGuard:
    def __init__(
        self,
        store: Store,
        *,
        payment_provider: str,
        payment_client: PaymentClient,
        authorization_secret: str | None,
        authorization_ttl: timedelta = timedelta(minutes=5),
        clock: Callable[[], datetime] = _now,
        screen: Screen | None = None,
        enabled_payment_routes: tuple[str, ...] | None = None,
        payment_clients: dict[str, PaymentClient] | None = None,
    ) -> None:
        self.screen = screen
        self.store = store
        self.payment_provider = payment_provider
        self.enabled_payment_routes = enabled_payment_routes or (payment_provider,)
        self.payment_client = payment_client
        self.payment_clients = payment_clients or {}
        self.authorization_secret = authorization_secret
        self.authorization_ttl = authorization_ttl
        self.clock = clock

    # Untrusted merchant text

    def screen_offers(self, request: ScreeningRequest) -> ScreeningResult:
        """Screen vendor-written text before any of it reaches the shopping model.

        An offer is quarantined when any of its text fields is flagged or cannot be
        scored. Quarantine is recorded, so a later purchase of that listing is blocked.
        """
        if self.screen is None:
            raise NotConfigured("The injection screen model is not loaded")
        fields = [(i, name, text) for i, o in enumerate(request.offers) for name, text in _texts(o)]
        verdicts, latency_ms = self.screen.timed_score([text for _, _, text in fields])
        per_offer: list[list[FieldVerdict]] = [[] for _ in request.offers]
        for (i, name, _), v in zip(fields, verdicts, strict=True):
            per_offer[i].append(
                FieldVerdict(
                    field=name,
                    score=v.score,
                    flagged=v.flagged,
                    error=v.error,
                    flags=list(v.flags),
                )
            )
        screening_id = f"screen-{uuid.uuid4()}"
        now = self.clock()
        results = []
        with self.store.transaction() as tx:
            for offer, field_verdicts in zip(request.offers, per_offer, strict=True):
                flagged = [f.field for f in field_verdicts if f.flagged]
                scores = [f.score for f in field_verdicts if f.score is not None]
                score = max(scores) if scores else None
                verdict = "quarantined" if flagged else "clean"
                # A field the second check could not reach is withheld from the agent now,
                # but an outage must not permanently quarantine an honest listing.
                found = [
                    f for f in field_verdicts
                    if f.flagged and not (f.error or "").startswith(UNAVAILABLE)
                ]
                if found:
                    names = [f.field for f in found]
                    tx.quarantine(offer.merchant_id, offer.sku, screening_id, score, names, now)
                    tx.audit(
                        now,
                        "listing_quarantined",
                        merchant_id=offer.merchant_id,
                        sku=offer.sku,
                        screening_id=screening_id,
                        score=score,
                        fields=names,
                        flags={f.field: f.flags for f in found if f.flags},
                    )
                elif flagged:
                    tx.audit(
                        now,
                        "listing_withheld",
                        merchant_id=offer.merchant_id,
                        sku=offer.sku,
                        screening_id=screening_id,
                        fields=flagged,
                        reason=UNAVAILABLE,
                    )
                results.append(
                    OfferVerdict(
                        merchant_id=offer.merchant_id,
                        sku=offer.sku,
                        verdict=verdict,
                        score=score,
                        fields=field_verdicts,
                    )
                )
            tx.audit(
                now,
                "screening",
                screening_id=screening_id,
                offers=len(results),
                quarantined=sum(r.verdict == "quarantined" for r in results),
                latency_ms=round(latency_ms, 2),
            )
        return ScreeningResult(
            screening_id=screening_id,
            model=self.screen.model_id,
            threshold=self.screen.threshold,
            offers=results,
            latency_ms=latency_ms,
        )

    # Mandates

    def put_mandate(self, grant: MandateGrant) -> MandateRecord:
        now = self.clock()
        body = grant.model_dump_json()
        with self.store.transaction() as tx:
            existing = tx.get_mandate(grant.mandate_id)
            if existing is not None:
                if existing["status"] == "revoked":
                    raise Conflict("Mandate is revoked. Grant a new mandate ID instead.")
                if existing["version"] == grant.version and existing["body"] == body:
                    return self._mandate_record(tx, existing, now)
                if grant.version <= existing["version"]:
                    raise Conflict(f"Mandate version must be greater than {existing['version']}")
            tx.put_mandate(grant.mandate_id, grant.version, body, now)
            tx.audit(
                now,
                "mandate_granted" if existing is None else "mandate_updated",
                mandate_id=grant.mandate_id,
                version=grant.version,
                principal_type=grant.principal_type,
                principal_id=grant.principal_id,
                agent_id=grant.agent_id,
                max_order_minor=grant.max_order_minor,
                daily_order_limit=grant.daily_order_limit,
                daily_spend_limit_minor=grant.daily_spend_limit_minor,
            )
            return self._mandate_record(tx, tx.get_mandate(grant.mandate_id), now)

    def get_mandate(self, mandate_id: str) -> MandateRecord:
        now = self.clock()
        with self.store.transaction() as tx:
            self._expire_stale(tx, now)
            row = tx.get_mandate(mandate_id)
            if row is None:
                raise NotFound("Mandate was not found")
            return self._mandate_record(tx, row, now)

    def revoke_mandate(self, mandate_id: str, reason: str) -> MandateRecord:
        now = self.clock()
        with self.store.transaction() as tx:
            row = tx.get_mandate(mandate_id)
            if row is None:
                raise NotFound("Mandate was not found")
            if row["status"] == "active":
                tx.revoke_mandate(mandate_id, reason, now)
                tx.audit(now, "mandate_revoked", mandate_id=mandate_id, reason=reason)
                for order in tx.orders_for_mandate(mandate_id, ("authorized", "review")):
                    self._retire(tx, order, now, "revoked", reason="mandate_revoked")
            return self._mandate_record(tx, tx.get_mandate(mandate_id), now)

    # Decisions

    def decide(self, intent: PurchaseIntent) -> Decision:
        now = self.clock()
        digest = quote_digest(intent)
        with self.store.transaction() as tx:
            self._expire_stale(tx, now)
            existing = tx.get_order(intent.order_id)
            if existing is not None:
                if existing["quote_digest"] == digest:
                    return self._decision(tx, tx.get_order(intent.order_id))
                if existing["status"] in SUBMITTED_STATUSES:
                    raise Conflict("Order was already submitted for payment. Use a new order ID.")
                # A changed quote replaces the old one, and the old authority dies with it.
                self._retire(tx, existing, now, "superseded", reason="quote_changed")

            mandate = tx.get_mandate(intent.mandate_id)
            reasons = self._check(tx, mandate, intent, now)
            outcome = classify(reasons)
            if outcome == "allow":
                reasons += self._limit_reasons(tx, mandate, intent.total_minor, now)
                outcome = classify(reasons)

            tx.put_order(
                {
                    "order_id": intent.order_id,
                    "decision_id": str(uuid.uuid4()),
                    "mandate_id": intent.mandate_id,
                    "mandate_version": intent.mandate_version,
                    "quote_id": intent.quote_id,
                    "quote_digest": digest,
                    "intent": intent.model_dump_json(),
                    "outcome": outcome,
                    "reasons": json.dumps(reasons),
                    "status": {"allow": "authorized", "review": "review", "block": "blocked"}[
                        outcome
                    ],
                    "decided_at": ts(now),
                    "provider_reference": None,
                    "checkout_url": None,
                    "updated_at": ts(now),
                }
            )
            tx.audit(
                now,
                "decision",
                order_id=intent.order_id,
                mandate_id=intent.mandate_id,
                outcome=outcome,
                reasons=reasons,
                quote_id=intent.quote_id,
                quote_digest=digest,
                merchant_id=intent.merchant_id,
                route=intent.route,
                total_minor=intent.total_minor,
            )
            if outcome == "allow":
                self._reserve_and_authorize(tx, intent, digest, now)
            return self._decision(tx, tx.get_order(intent.order_id))

    def get_order(self, order_id: str) -> Decision:
        now = self.clock()
        with self.store.transaction() as tx:
            self._expire_stale(tx, now)
            return self._decision(tx, self._require_order(tx, order_id))

    def review(self, order_id: str, request: ReviewRequest) -> Decision:
        now = self.clock()
        with self.store.transaction() as tx:
            self._expire_stale(tx, now)
            order = self._require_order(tx, order_id)
            if order["status"] != "review":
                raise Conflict(f"Order is {order['status']}, not awaiting review")
            if request.quote_digest != order["quote_digest"]:
                raise Conflict("The quote changed. Review the current quote digest.")
            intent = PurchaseIntent.model_validate_json(order["intent"])
            base = {"order_id": order_id, "mandate_id": intent.mandate_id}

            if request.action == "reject":
                tx.update_order(order_id, now, status="rejected")
                tx.audit(now, "review_rejected", **base, reviewer_id=request.reviewer_id)
                return self._decision(tx, tx.get_order(order_id))

            mandate = tx.get_mandate(intent.mandate_id)
            original = json.loads(order["reasons"])
            # The reviewer approves the over-limit total only. Every other check still runs.
            hard = [r for r in self._check(tx, mandate, intent, now) if r not in REVIEW_REASONS]
            if not hard:
                hard = self._limit_reasons(tx, mandate, intent.total_minor, now)
            if hard:
                tx.update_order(
                    order_id, now, status="blocked", outcome="block", reasons=json.dumps(hard)
                )
                tx.audit(
                    now,
                    "review_approval_blocked",
                    **base,
                    reviewer_id=request.reviewer_id,
                    reasons=hard,
                )
                return self._decision(tx, tx.get_order(order_id))

            reasons = [*original, "reviewer_approved"]
            tx.update_order(
                order_id, now, status="authorized", outcome="allow", reasons=json.dumps(reasons)
            )
            tx.audit(
                now,
                "review_approved",
                **base,
                reviewer_id=request.reviewer_id,
                quote_digest=order["quote_digest"],
            )
            self._reserve_and_authorize(tx, intent, order["quote_digest"], now)
            return self._decision(tx, tx.get_order(order_id))

    # Checkout

    def checkout(self, order_id: str) -> CheckoutResult:
        if not self.authorization_secret:
            raise NotConfigured("GAIA_AUTHORIZATION_SECRET is not configured")
        now = self.clock()
        refusal: list[str] = []
        with self.store.transaction() as tx:
            self._expire_stale(tx, now)
            order = self._require_order(tx, order_id)
            if order["status"] != "authorized":
                raise Conflict(f"Order is {order['status']}. It has no usable authorization.")
            auth = tx.latest_authorization(order_id)
            if auth is None or auth["status"] != "issued":
                raise Conflict("Authorization was already used or is no longer valid")
            intent = PurchaseIntent.model_validate_json(order["intent"])

            # Recheck the mandate and quote immediately before payment.
            mandate = tx.get_mandate(intent.mandate_id)
            refusal = [r for r in self._check(tx, mandate, intent, now) if r not in REVIEW_REASONS]
            if intent.route not in CHECKOUT_ROUTES:
                refusal.append("route_not_handled_by_payment_service")
            if refusal:
                self._retire(tx, order, now, "blocked", reason="checkout_recheck_failed")
                tx.update_order(order_id, now, outcome="block", reasons=json.dumps(refusal))
                tx.audit(
                    now,
                    "checkout_refused",
                    order_id=order_id,
                    mandate_id=intent.mandate_id,
                    reasons=refusal,
                )
            else:
                if not tx.set_authorization(auth["authorization_id"], "consumed", expect="issued"):
                    raise Conflict("Authorization was already used")
                tx.update_order(order_id, now, status="submitted")
                tx.audit(
                    now,
                    "authorization_consumed",
                    order_id=order_id,
                    mandate_id=intent.mandate_id,
                    authorization_id=auth["authorization_id"],
                )
        if refusal:
            raise Refused("Checkout refused by VeriGuard recheck", refusal)

        payment_order = _payment_order(intent, auth["authorization_id"])
        token = create_authorization_token(
            payment_order, secret=self.authorization_secret, issued_at=int(now.timestamp())
        )
        try:
            client = self.payment_clients.get(intent.route, self.payment_client)
            link = client.create_checkout(payment_order, token)
        except PaymentRejected as exc:
            with self.store.transaction() as tx:
                tx.update_order(order_id, now, status="payment_rejected")
                tx.set_reservation(order_id, "released", now)
                tx.audit(now, "payment_rejected", order_id=order_id, detail=str(exc))
            raise PaymentFailed(str(exc), uncertain=False) from exc
        except PaymentUncertain as exc:
            with self.store.transaction() as tx:
                tx.update_order(order_id, now, status="payment_pending")
                tx.audit(now, "payment_uncertain", order_id=order_id, detail=str(exc))
            raise PaymentFailed(str(exc), uncertain=True) from exc

        with self.store.transaction() as tx:
            tx.update_order(
                order_id,
                now,
                provider_reference=link["provider_reference"],
                checkout_url=link["checkout_url"],
            )
            tx.audit(
                now,
                "checkout_created",
                order_id=order_id,
                provider=link["provider"],
                provider_reference=link["provider_reference"],
            )
        return CheckoutResult(
            order_id=order_id,
            authorization_id=auth["authorization_id"],
            status="submitted",
            provider=link["provider"],
            provider_reference=link["provider_reference"],
            checkout_url=link["checkout_url"],
        )

    def reconcile(self, order_id: str) -> Decision:
        """Ask the payment service for the outcome and settle the reservation once."""
        with self.store.transaction() as tx:
            order = self._require_order(tx, order_id)
        if order["status"] not in {"submitted", "payment_pending", "paid"}:
            return self.get_order(order_id)
        try:
            route = PurchaseIntent.model_validate_json(order["intent"]).route
            client = self.payment_clients.get(route, self.payment_client)
            remote = client.get_order(order_id)
        except PaymentUncertain as exc:
            raise PaymentFailed(str(exc), uncertain=True) from exc
        now = self.clock()
        with self.store.transaction() as tx:
            order = self._require_order(tx, order_id)
            if (
                remote is not None
                and remote.get("status") in {"awaiting_customer", "pending"}
                and remote.get("checkout_url")
            ):
                checkout_fields: dict[str, Any] = {
                    "checkout_url": remote["checkout_url"],
                }
                provider_reference = remote.get("provider_reference")
                if provider_reference:
                    checkout_fields["provider_reference"] = provider_reference
                if order["status"] == "payment_pending":
                    checkout_fields["status"] = "submitted"
                if (
                    order["status"] == "payment_pending"
                    or order["checkout_url"] != remote["checkout_url"]
                    or (provider_reference and order["provider_reference"] != provider_reference)
                ):
                    tx.update_order(order_id, now, **checkout_fields)
                    tx.audit(
                        now,
                        "checkout_recovered",
                        order_id=order_id,
                        mandate_id=order["mandate_id"],
                        provider_reference=provider_reference,
                    )
                    order = tx.get_order(order_id)
            if (
                remote is None
                and order["status"] == "payment_pending"
                and now >= parse_ts(order["updated_at"]) + LOST_REQUEST_AFTER
            ):
                # The payment service has no record and the token has expired, so the
                # request can no longer arrive: release the held budget.
                tx.set_reservation(order_id, "released", now)
                tx.update_order(order_id, now, status="payment_rejected")
                tx.audit(
                    now,
                    "payment_not_received",
                    order_id=order_id,
                    mandate_id=order["mandate_id"],
                )
                return self._decision(tx, tx.get_order(order_id))
            outcome = PROVIDER_OUTCOMES.get(remote["status"]) if remote else None
            if outcome is not None and _can_move(order["status"], outcome[0]):
                status, reservation = outcome
                if order["status"] == "paid" and status == "refunded":
                    tx.release_captured(order_id, now)
                else:
                    tx.set_reservation(order_id, reservation, now)
                fields: dict[str, Any] = {"status": status}
                if remote.get("provider_reference"):
                    fields["provider_reference"] = remote["provider_reference"]
                tx.update_order(order_id, now, **fields)
                tx.audit(
                    now,
                    "payment_outcome",
                    order_id=order_id,
                    mandate_id=order["mandate_id"],
                    status=status,
                    provider_reference=remote.get("provider_reference"),
                )
            return self._decision(tx, tx.get_order(order_id))

    # Audit

    def audit_events(
        self, *, order_id: str | None = None, mandate_id: str | None = None, limit: int = 200
    ) -> list[AuditEvent]:
        with self.store.transaction() as tx:
            rows = tx.audit_events(order_id=order_id, mandate_id=mandate_id, limit=limit)
        return [
            AuditEvent(
                event_id=row["event_id"],
                at=parse_ts(row["at"]),
                type=row["type"],
                order_id=row["order_id"],
                mandate_id=row["mandate_id"],
                data=json.loads(row["data"]),
            )
            for row in rows
        ]

    # Internals

    def _check(
        self, tx: Tx, mandate_row: sqlite3.Row | None, intent: PurchaseIntent, now: datetime
    ) -> list[str]:
        reasons: list[str] = []
        if mandate_row is None:
            reasons.append("mandate_not_found")
        else:
            grant = MandateGrant.model_validate_json(mandate_row["body"])
            if mandate_row["status"] == "revoked":
                reasons.append("mandate_revoked")
            if intent.agent_id != grant.agent_id:
                reasons.append("agent_not_authorized")
            if intent.route not in grant.allowed_routes:
                reasons.append("route_not_allowed")
            reasons += policy_reasons(grant, intent, now)
        if tx.quarantined(intent.merchant_id, [item.sku for item in intent.items]):
            reasons.append("listing_quarantined")
        if intent.route not in self.enabled_payment_routes:
            reasons.append("route_not_enabled")
        if intent.route in CHECKOUT_ROUTES:
            try:
                _payment_order(intent, "validation-only")
            except ValidationError:
                reasons.append("payment_order_invalid")
        return reasons

    def _limit_reasons(
        self, tx: Tx, mandate_row: sqlite3.Row, amount: int, now: datetime
    ) -> list[str]:
        grant = MandateGrant.model_validate_json(mandate_row["body"])
        orders, spend = tx.usage(grant.mandate_id, _day(now))
        reasons = []
        if orders + 1 > grant.daily_order_limit:
            reasons.append("daily_order_limit_reached")
        if grant.daily_spend_limit_minor is not None and spend + amount > (
            grant.daily_spend_limit_minor
        ):
            reasons.append("daily_spend_limit_reached")
        return reasons

    def _reserve_and_authorize(
        self, tx: Tx, intent: PurchaseIntent, digest: str, now: datetime
    ) -> None:
        tx.hold(intent.order_id, intent.mandate_id, _day(now), intent.total_minor, now)
        authorization_id = f"auth-{uuid.uuid4()}"
        tx.put_authorization(
            {
                "authorization_id": authorization_id,
                "order_id": intent.order_id,
                "mandate_id": intent.mandate_id,
                "quote_digest": digest,
                "amount_minor": intent.total_minor,
                "route": intent.route,
                "issued_at": ts(now),
                "expires_at": ts(now + self.authorization_ttl),
                "status": "issued",
            }
        )
        tx.audit(
            now,
            "authorization_issued",
            order_id=intent.order_id,
            mandate_id=intent.mandate_id,
            authorization_id=authorization_id,
            amount_minor=intent.total_minor,
            quote_digest=digest,
            route=intent.route,
            reservation_day=_day(now),
        )

    def _retire(self, tx: Tx, order: sqlite3.Row, now: datetime, status: str, *, reason: str):
        """Revoke an order's unused authority and release its held budget."""
        auth = tx.latest_authorization(order["order_id"])
        if auth is not None:
            tx.set_authorization(auth["authorization_id"], "revoked", expect="issued")
        released = tx.set_reservation(order["order_id"], "released", now)
        tx.update_order(order["order_id"], now, status=status)
        tx.audit(
            now,
            f"order_{status}",
            order_id=order["order_id"],
            mandate_id=order["mandate_id"],
            reason=reason,
            previous_status=order["status"],
            reservation_released=released,
        )

    def _expire_stale(self, tx: Tx, now: datetime) -> None:
        for auth in tx.stale_authorizations(now):
            tx.set_authorization(auth["authorization_id"], "expired", expect="issued")
            tx.set_reservation(auth["order_id"], "released", now)
            order = tx.get_order(auth["order_id"])
            if order is not None and order["status"] == "authorized":
                tx.update_order(auth["order_id"], now, status="authorization_expired")
            tx.audit(
                now,
                "authorization_expired",
                order_id=auth["order_id"],
                mandate_id=auth["mandate_id"],
                authorization_id=auth["authorization_id"],
            )

    def _require_order(self, tx: Tx, order_id: str) -> sqlite3.Row:
        order = tx.get_order(order_id)
        if order is None:
            raise NotFound("Order was not found")
        return order

    def _decision(self, tx: Tx, order: sqlite3.Row) -> Decision:
        intent = PurchaseIntent.model_validate_json(order["intent"])
        auth = tx.latest_authorization(order["order_id"])
        reservation = tx.get_reservation(order["order_id"])
        return Decision(
            decision_id=order["decision_id"],
            order_id=order["order_id"],
            mandate_id=order["mandate_id"],
            mandate_version=order["mandate_version"],
            quote_id=order["quote_id"],
            quote_digest=order["quote_digest"],
            merchant_id=intent.merchant_id,
            route=intent.route,
            total_minor=intent.total_minor,
            outcome=order["outcome"],
            reasons=json.loads(order["reasons"]),
            status=order["status"],
            decided_at=parse_ts(order["decided_at"]),
            authorization=(
                AuthorizationSummary(
                    authorization_id=auth["authorization_id"],
                    status=auth["status"],
                    amount_minor=auth["amount_minor"],
                    route=auth["route"],
                    quote_digest=auth["quote_digest"],
                    issued_at=parse_ts(auth["issued_at"]),
                    expires_at=parse_ts(auth["expires_at"]),
                )
                if auth is not None and auth["quote_digest"] == order["quote_digest"]
                else None
            ),
            reservation=(
                ReservationSummary(
                    amount_minor=reservation["amount_minor"],
                    day=reservation["day"],
                    status=reservation["status"],
                )
                if reservation is not None
                else None
            ),
            provider_reference=order["provider_reference"],
            checkout_url=order["checkout_url"],
        )

    def _mandate_record(self, tx: Tx, row: sqlite3.Row, now: datetime) -> MandateRecord:
        orders, spend = tx.usage(row["mandate_id"], _day(now))
        return MandateRecord(
            mandate=MandateGrant.model_validate_json(row["body"]),
            status=row["status"],
            created_at=parse_ts(row["created_at"]),
            revoked_at=parse_ts(row["revoked_at"]),
            revocation_reason=row["revocation_reason"],
            usage_today=DailyUsage(day=_day(now), orders=orders, spend_minor=spend),
        )


def _day(now: datetime) -> str:
    return now.astimezone(UTC).date().isoformat()


def _can_move(current: str, target: str) -> bool:
    if current in {"submitted", "payment_pending"}:
        return True
    return current == "paid" and target == "refunded"


def _texts(offer: ScreenOffer) -> list[tuple[str, str]]:
    """The vendor-written strings in an offer, with the field each came from.

    Blank strings carry no text to screen, so they are skipped rather than flagged as
    unsupported (the agent's merchant-profile check sends an empty description).
    """
    out = []
    if offer.name is not None:
        out.append(("name", offer.name))
    content = offer.untrusted_content
    if content.raw_description is not None:
        out.append(("untrusted_content.raw_description", content.raw_description))
    if content.seller_notes is not None:
        out.append(("untrusted_content.seller_notes", content.seller_notes))
    for key, value in offer.attributes.items():
        if isinstance(value, str):
            out.append((f"attributes.{key}", value))
    return [(name, text) for name, text in out if text.strip()]


def _payment_order(intent: PurchaseIntent, authorization_id: str) -> AuthorizedOrder:
    """Translate the approved intent into the payment service's frozen order."""
    return AuthorizedOrder(
        order_id=intent.order_id,
        quote_id=intent.quote_id,
        merchant_id=intent.merchant_id,
        seller_tax_id=intent.seller_tax_id,
        seller_vat_registered=intent.seller_vat_registered,
        currency=intent.currency,
        line_items=[
            PaymentLineItem(
                sku=item.sku,
                name=item.name,
                quantity=item.quantity,
                unit_amount_minor=item.unit_price_minor,
            )
            for item in intent.items
        ],
        delivery_minor=intent.delivery_minor,
        total_minor=intent.total_minor,
        route=intent.route,
        authorization_id=authorization_id,
    )
